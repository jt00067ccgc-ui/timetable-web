"""
Web worker: runs the existing Genetic Algorithm for ONE job folder.

Usage:
    python worker.py --job storage/jobs/<job_id> [--population N] [--generations N]

Reads  : <job>/instructors.xlsx, <job>/schedule.xlsx   (or schedule_1.xlsx, schedule_2.xlsx ...)
Writes : <job>/progress.json   (live progress, polled by PHP)
         <job>/result.json     (summary, unscheduled list, conflicts, schedule entries)
         <job>/exports/...     (all Excel exports from the original ExportManager)
         <job>/schedules.zip   (zip of all exported schedules)
Stop   : create an empty file <job>/STOP  -> GA stops after the current generation.
"""

import argparse
import glob
import json
import os
import sys
import time
import traceback
import zipfile
import logging

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

logging.disable(logging.CRITICAL)  # keep stdout clean; progress goes to progress.json

DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']


def write_json(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def slot_time(slot):
    m = 7 * 60 + slot * 30
    return f"{m // 60:02d}:{m % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--job', required=True)
    ap.add_argument('--population', type=int, default=0)
    ap.add_argument('--generations', type=int, default=0)
    args = ap.parse_args()

    job = os.path.abspath(args.job)
    prog_path = os.path.join(job, 'progress.json')
    stop_path = os.path.join(job, 'STOP')
    started = time.time()
    state = {'status': 'running', 'phase': 'loading', 'generation': 0, 'generations': 0,
             'fitness': None, 'message': 'Reading Excel files...', 'hard': 0, 'soft': 0,
             'unscheduled': 0, 'elapsed': 0}

    def save_state(**kw):
        state.update(kw)
        state['elapsed'] = round(time.time() - started, 1)
        write_json(prog_path, state)

    try:
        save_state()
        from config import get_config
        from io_utils import load_instructor_file, load_section_files, ExportManager
        from ga_engine import EnhancedGA
        import pandas as pd

        # ---------- 1. LOAD ----------
        inst_file = os.path.join(job, 'instructors.xlsx')
        sched_files = sorted(glob.glob(os.path.join(job, 'schedule*.xlsx')))
        if not os.path.exists(inst_file):
            raise ValueError('No instructor preference file was uploaded.')
        if not sched_files:
            raise ValueError('No schedule file was uploaded.')

        load_instructor_file(inst_file)

        # keep the original filename as the "program name" (stored by PHP in meta.json)
        meta = {}
        meta_path = os.path.join(job, 'meta.json')
        if os.path.exists(meta_path):
            with open(meta_path, encoding='utf-8') as f:
                meta = json.load(f)
        names = meta.get('schedule_names', {})
        assignments = []
        for sf in sched_files:
            part = load_section_files([sf])
            pname = names.get(os.path.basename(sf))
            if pname:
                from io_utils import get_program_name_from_filename
                p = get_program_name_from_filename(pname)
                for a in part:
                    a['program_name'] = p
            assignments.extend(part)

        room_counts = meta.get('room_counts')
        actual_room_types = {assignment['room_type'] for assignment in assignments}
        if not isinstance(room_counts, dict) or set(room_counts) != actual_room_types:
            raise ValueError('Enter a room quantity for every room type found in the schedule files.')
        validated_room_counts = {}
        for room_type, count in room_counts.items():
            if isinstance(count, bool) or not isinstance(count, int) or count < 0 or count > 500:
                raise ValueError(f'Room quantity for "{room_type}" must be a whole number from 0 to 500.')
            validated_room_counts[room_type] = count

        # ---------- 2. PRE-CHECK: subjects with no eligible instructor ----------
        pre_unsched = []
        for a in assignments:
            if not a['eligible_instructors']:
                pre_unsched.append({
                    'program': a['program_name'], 'year': a['year_level'], 'section': a['section'],
                    'subject': a['subject_code'], 'instructor': '',
                    'type': 'UNSCHEDULED',
                    'reason': 'No instructor is eligible to teach this subject (it is not listed in the instructor file’s "Can Teach" field).',
                    'severity': 'hard'})

        cfg = get_config(len(assignments))
        cfg['room_counts'] = validated_room_counts
        if args.population:
            cfg['population_size'] = args.population
        if args.generations:
            cfg['generations'] = args.generations

        save_state(phase='optimizing', generations=cfg['generations'],
                   message=f'Scheduling {len(assignments)} subjects...')

        # ---------- 3. RUN GA ----------
        last_write = [0.0]

        def cb(gen, fit, msg, tag='[GA]'):
            now = time.time()
            if gen == 0 and tag == '[GA]':
                return
            if now - last_write[0] < 0.5 and gen % 10 != 0:
                return
            last_write[0] = now
            hard = soft = unsched = 0
            try:
                import re
                m = re.search(r'Hard: (\d+), Soft: (\d+)', msg)
                if m:
                    hard, soft = int(m.group(1)), int(m.group(2))
                m = re.search(r'Unscheduled: (\d+)', msg)
                unsched = int(m.group(1)) if m else 0
            except Exception:
                pass
            save_state(generation=gen, fitness=fit, hard=hard, soft=soft, unscheduled=unsched,
                       message='Optimizing the schedule...')

        ga = EnhancedGA(assignments, cfg, progress_callback=cb)

        import threading

        def watch_stop():
            while not getattr(ga, '_done', False):
                if os.path.exists(stop_path):
                    ga.stop_requested = True
                    return
                time.sleep(0.5)

        threading.Thread(target=watch_stop, daemon=True).start()
        best, _, _, stats = ga.evolve()
        ga._done = True
        stopped = os.path.exists(stop_path)

        # ---------- 4. EXPORT ----------
        save_state(phase='exporting', message='Exporting Excel schedules...')
        export_dir = os.path.join(job, 'exports')
        ExportManager.EXPORT_DIR = export_dir
        results = ExportManager.export_all_schedules(best, assignments, cfg)

        # ---------- 5. BUILD RESULT JSON ----------
        entries = []
        for g in best.genes:
            entries.append({
                'program': g.program_name, 'year': g.year_level, 'section': g.section,
                'subject': g.subject_code, 'instructor': g.instructor, 'room': g.room_id,
                'room_type': g.room_type,
                'day': g.day_index, 'start': g.time_slot_index, 'slots': g.duration_slots,
                'start_time': slot_time(g.time_slot_index),
                'end_time': slot_time(g.time_slot_index + g.duration_slots),
                'hours': g.duration_hours,
            })

        problems = list(pre_unsched)
        seen_pre = {(p['section'], p['subject']) for p in pre_unsched}
        report = results.get('conflict_report')
        if report and os.path.exists(report):
            df = pd.read_excel(report, dtype=str).fillna('')
            for _, r in df.iterrows():
                ctype = r.get('Conflict Type', '')
                if ctype in ('NONE', 'constraint_violation'):
                    continue
                if (r.get('Section'), r.get('Subject Code')) in seen_pre and ctype == 'UNSCHEDULED':
                    continue
                soft = ctype in ('preferred_days_violated', 'workload_imbalance',
                                 'section_day_hours_violation', 'section_day_overload')
                problems.append({
                    'program': r.get('Program', ''), 'year': r.get('Year Level', ''),
                    'section': r.get('Section', ''), 'subject': r.get('Subject Code', ''),
                    'instructor': r.get('Instructor', ''), 'day': r.get('Day', ''),
                    'time': r.get('Time Slot', ''), 'type': ctype,
                    'reason': r.get('Description', '') or r.get('Reason', ''),
                    'severity': 'soft' if soft else 'hard'})

        # de-duplicate identical rows (the GA may report the same violation twice)
        uniq, keys = [], set()
        for p in problems:
            k = (p['section'], p['subject'], p['type'], p.get('day', ''), p.get('time', ''), p['reason'])
            if k not in keys:
                keys.add(k)
                uniq.append(p)
        problems = uniq

        n_unsched = sum(1 for p in problems if p['type'] == 'UNSCHEDULED')
        summary = {
            'total': len(assignments),
            'scheduled': len(best.genes),
            'unscheduled': n_unsched,
            'hard_conflicts': sum(1 for p in problems if p['severity'] == 'hard' and p['type'] != 'UNSCHEDULED'),
            'soft_conflicts': sum(1 for p in problems if p['severity'] == 'soft'),
            'coverage': round(len(best.genes) / max(1, len(assignments)) * 100, 1),
            'generations_run': stats.get('generations_run'),
            'seconds': round(stats.get('execution_time', 0), 1),
            'stopped_by_user': stopped,
        }

        # ---------- 6. ZIP ----------
        zip_path = os.path.join(job, 'schedules.zip')
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
            for root, _, files in os.walk(export_dir):
                for fn in files:
                    full = os.path.join(root, fn)
                    z.write(full, os.path.relpath(full, export_dir))

        write_json(os.path.join(job, 'result.json'), {
            'summary': summary, 'problems': problems, 'entries': entries,
            'days': DAYS,
        })
        save_state(status='done', phase='done', generation=state['generations'],
                   unscheduled=n_unsched, message='Complete!')

    except Exception as e:  # noqa
        traceback.print_exc()
        save_state(status='error', phase='error', message=str(e))
        sys.exit(1)


if __name__ == '__main__':
    main()

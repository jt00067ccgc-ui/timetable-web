"""
Input/Output utilities with enhanced Excel styling and 30-minute time slots.
NOW USES RAW SCHEDULE DATA (dicts) to ensure UI/Excel consistency.
FIXED: Instructor, section, and room duplication by normalizing names during export.
FIXED: Each export uses a temporary directory, so old files do not accumulate.
"""

import os
import csv
import logging
from datetime import datetime
from typing import List, Dict, Tuple, Optional

try:
    import pandas as pd
    import openpyxl
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    pd = None
    openpyxl = None

logger = logging.getLogger(__name__)

class ImportValidator:
    """Validates imported timetable data. Supports multi-sheet Excel."""
    
    REQUIRED_COLUMNS = ['Instructor Name', 'Subject Code', 'Duration Hours']
    OPTIONAL_COLUMNS = ['Preferred Days', 'Room Type', 'Section']
    VALID_ROOM_TYPES = ['Lecture', 'ComLab', 'Online', 'Gym']
    VALID_DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
    VALID_DURATIONS = [1, 1.5, 2, 3, 4, 5, 6]
    
    @staticmethod
    def _parse_preferred_days(pref_str: str) -> List[int]:
        if not pref_str or pref_str.strip() == '':
            return []
        cleaned = pref_str.replace(',', ';')
        days = [d.strip() for d in cleaned.split(';') if d.strip()]
        result = []
        for day in days:
            if day in ImportValidator.VALID_DAYS:
                result.append(ImportValidator.VALID_DAYS.index(day))
        return result
    
    @staticmethod
    def validate_csv(file_path: str) -> Tuple[bool, str, List[Dict]]:
        try:
            if not os.path.exists(file_path):
                return False, f"File not found: {file_path}", []
            with open(file_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                if not reader.fieldnames:
                    return False, "CSV file is empty or malformed", []
                missing_cols = [col for col in ImportValidator.REQUIRED_COLUMNS 
                               if col not in reader.fieldnames]
                if missing_cols:
                    return False, f"Missing required columns: {', '.join(missing_cols)}", []
                rows = list(reader)
                parsed_data = []
                errors = []
                for idx, row in enumerate(rows, start=2):
                    if not row.get('Instructor Name', '').strip():
                        errors.append(f"Row {idx}: Instructor Name is empty")
                        continue
                    if not row.get('Subject Code', '').strip():
                        errors.append(f"Row {idx}: Subject Code is empty")
                        continue
                    section = row.get('Section', '').strip() or 'Default'
                    duration_str = row.get('Duration Hours', '').strip()
                    try:
                        duration = float(duration_str)
                        if duration not in ImportValidator.VALID_DURATIONS:
                            errors.append(f"Row {idx}: Duration Hours must be 1, 1.5, 2, 3, 4, 5, or 6 (got {duration})")
                            continue
                    except ValueError:
                        errors.append(f"Row {idx}: Duration Hours must be a number")
                        continue
                    pref_str = row.get('Preferred Days', '').strip()
                    preferred_days = ImportValidator._parse_preferred_days(pref_str)
                    room_type = row.get('Room Type', 'Lecture').strip()
                    if room_type not in ImportValidator.VALID_ROOM_TYPES:
                        errors.append(f"Row {idx}: Invalid Room Type (must be Lecture, ComLab, Online, or Gym)")
                        continue
                    parsed_data.append({
                        'instructor': row['Instructor Name'].strip(),
                        'section': section,
                        'subject_code': row['Subject Code'].strip(),
                        'preferred_days': preferred_days,
                        'duration_hours': duration,
                        'room_type': room_type,
                        'requires_comlab': room_type == 'ComLab',
                    })
                if errors:
                    return False, "\n".join(errors[:10]), []
                return True, "", parsed_data
        except Exception as e:
            return False, f"Error: {str(e)}", []
    
    @staticmethod
    def validate_excel(file_path: str) -> Tuple[bool, str, List[Dict]]:
        try:
            if not pd:
                return False, "pandas required for Excel support", []
            if not os.path.exists(file_path):
                return False, f"File not found: {file_path}", []
            all_sheets = pd.read_excel(file_path, sheet_name=None, dtype=str)
            if not all_sheets:
                return False, "Excel file is empty", []
            parsed_data = []
            errors = []
            for sheet_name, df in all_sheets.items():
                df.columns = [col.strip() for col in df.columns]
                has_section_col = 'Section' in df.columns
                missing = [col for col in ImportValidator.REQUIRED_COLUMNS 
                          if col not in df.columns]
                if missing:
                    errors.append(f"Sheet '{sheet_name}' missing columns: {', '.join(missing)}")
                    continue
                for idx, row in df.iterrows():
                    row_num = idx + 2
                    if pd.isna(row.get('Instructor Name')):
                        errors.append(f"Sheet '{sheet_name}', Row {row_num}: Instructor Name is empty")
                        continue
                    if pd.isna(row.get('Subject Code')):
                        errors.append(f"Sheet '{sheet_name}', Row {row_num}: Subject Code is empty")
                        continue
                    if has_section_col and not pd.isna(row.get('Section')):
                        section = str(row['Section']).strip()
                    else:
                        section = sheet_name.strip()
                    if not section:
                        section = sheet_name.strip() or 'Default'
                    duration_val = row.get('Duration Hours')
                    if pd.isna(duration_val):
                        errors.append(f"Sheet '{sheet_name}', Row {row_num}: Duration Hours is empty")
                        continue
                    try:
                        duration = float(duration_val)
                        if duration not in ImportValidator.VALID_DURATIONS:
                            errors.append(f"Sheet '{sheet_name}', Row {row_num}: Duration must be 1, 1.5, 2, 3, 4, 5, or 6")
                            continue
                    except:
                        errors.append(f"Sheet '{sheet_name}', Row {row_num}: Invalid duration")
                        continue
                    pref_val = row.get('Preferred Days')
                    preferred_days = []
                    if not pd.isna(pref_val) and str(pref_val).strip():
                        preferred_days = ImportValidator._parse_preferred_days(str(pref_val))
                    room_val = row.get('Room Type')
                    room_type = 'Lecture'
                    if not pd.isna(room_val):
                        room_type = str(room_val).strip()
                    if room_type not in ImportValidator.VALID_ROOM_TYPES:
                        errors.append(f"Sheet '{sheet_name}', Row {row_num}: Invalid Room Type (must be Lecture, ComLab, Online, or Gym)")
                        continue
                    parsed_data.append({
                        'instructor': str(row['Instructor Name']).strip(),
                        'section': section,
                        'subject_code': str(row['Subject Code']).strip(),
                        'preferred_days': preferred_days,
                        'duration_hours': duration,
                        'room_type': room_type,
                        'requires_comlab': room_type == 'ComLab',
                    })
            if errors:
                return False, "\n".join(errors[:20]), []
            if not parsed_data:
                return False, "No valid data found in any sheet", []
            return True, "", parsed_data
        except Exception as e:
            return False, f"Error: {str(e)}", []

class ExportManager:
    """Manages export with beautiful Excel styling - USING RAW SCHEDULE DATA."""

    ROOM_SCHEDULE_DIR = "room_schedules"
    INSTRUCTOR_SCHEDULE_DIR = "instructor_schedules"
    SECTION_SCHEDULE_DIR = "section_schedules"
    CONFLICT_REPORT_DIR = "conflict_reports"

    COLORS = {
        'header_bg': '366092',
        'header_font': 'FFFFFF',
        'even_row': 'E8F0F8',
        'odd_row': 'FFFFFF',
        'border': 'BDD7EE',
        'lunch_bg': 'FFCCCC',
        'lunch_font': 'CC0000',
        'lunch_a_bg': 'FFE6CC',
        'lunch_b_bg': 'CCFFCC',
        'lunch_c_bg': 'CCE6FF',
        'lunch_d_bg': 'E6CCFF',
        'conflict_bg': 'FF9999',
        'overlap_bg': 'FFCCCC',
    }

    LUNCH_OPTIONS = [
        {'start': 9, 'end': 11, 'label': '11:30 AM - 12:30 PM', 'color': 'lunch_a_bg'},
        {'start': 8, 'end': 10, 'label': '11:00 AM - 12:00 NN', 'color': 'lunch_b_bg'},
        {'start': 10, 'end': 12, 'label': '12:00 NN - 1:00 PM', 'color': 'lunch_c_bg'},
        {'start': 11, 'end': 13, 'label': '12:30 PM - 1:30 PM', 'color': 'lunch_d_bg'},
    ]

    @staticmethod
    def ensure_export_dir(base_dir: str):
        subdirs = [
            base_dir,
            os.path.join(base_dir, ExportManager.ROOM_SCHEDULE_DIR),
            os.path.join(base_dir, ExportManager.INSTRUCTOR_SCHEDULE_DIR),
            os.path.join(base_dir, ExportManager.SECTION_SCHEDULE_DIR),
            os.path.join(base_dir, ExportManager.CONFLICT_REPORT_DIR),
        ]
        for subdir in subdirs:
            if not os.path.exists(subdir):
                os.makedirs(subdir)
                logger.info(f"Created directory: {subdir}")

    @staticmethod
    def get_timestamp_filename(prefix: str = "timetable") -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{prefix}_{timestamp}.xlsx"

    @staticmethod
    def time_slot_to_time(slot_index: int) -> str:
        total_minutes = 7 * 60 + slot_index * 30
        start_hour = total_minutes // 60
        start_minute = total_minutes % 60
        end_minutes = total_minutes + 30
        end_hour = end_minutes // 60
        end_minute = end_minutes % 60

        def fmt(h, m):
            if h == 0:
                h12 = 12
                suf = 'A'
            elif h < 12:
                h12 = h
                suf = 'A'
            elif h == 12:
                h12 = 12
                suf = 'N' if m == 0 else 'P'
            else:
                h12 = h - 12
                suf = 'P'
            return f"{h12}:{m:02d}{suf}"

        return f"{fmt(start_hour, start_minute)}-{fmt(end_hour, end_minute)}"

    @staticmethod
    def get_lunch_info(lunch_option: int) -> Dict:
        if 0 <= lunch_option < len(ExportManager.LUNCH_OPTIONS):
            return ExportManager.LUNCH_OPTIONS[lunch_option]
        return ExportManager.LUNCH_OPTIONS[0]

    @staticmethod
    def get_lunch_label(lunch_option: int) -> str:
        return ExportManager.get_lunch_info(lunch_option)['label']

    @staticmethod
    def get_lunch_slots(lunch_option: int) -> List[int]:
        info = ExportManager.get_lunch_info(lunch_option)
        return list(range(info['start'], info['end']))

    @staticmethod
    def apply_excel_styling(workbook, sheet_name: str, lunch_option: int = -1, config: Dict = None):
        ws = workbook[sheet_name]
        header_fill = PatternFill(start_color=ExportManager.COLORS['header_bg'], 
                                  end_color=ExportManager.COLORS['header_bg'], 
                                  fill_type="solid")
        header_font = Font(bold=True, color=ExportManager.COLORS['header_font'], size=11)
        header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        even_row_fill = PatternFill(start_color=ExportManager.COLORS['even_row'], 
                                    end_color=ExportManager.COLORS['even_row'], 
                                    fill_type="solid")
        border = Border(
            left=Side(style='thin', color=ExportManager.COLORS['border']),
            right=Side(style='thin', color=ExportManager.COLORS['border']),
            top=Side(style='thin', color=ExportManager.COLORS['border']),
            bottom=Side(style='thin', color=ExportManager.COLORS['border'])
        )

        lunch_a_fill = PatternFill(start_color=ExportManager.COLORS['lunch_a_bg'], 
                                   end_color=ExportManager.COLORS['lunch_a_bg'], 
                                   fill_type="solid")
        lunch_b_fill = PatternFill(start_color=ExportManager.COLORS['lunch_b_bg'], 
                                   end_color=ExportManager.COLORS['lunch_b_bg'], 
                                   fill_type="solid")
        lunch_c_fill = PatternFill(start_color=ExportManager.COLORS['lunch_c_bg'], 
                                   end_color=ExportManager.COLORS['lunch_c_bg'], 
                                   fill_type="solid")
        lunch_d_fill = PatternFill(start_color=ExportManager.COLORS['lunch_d_bg'], 
                                   end_color=ExportManager.COLORS['lunch_d_bg'], 
                                   fill_type="solid")
        lunch_font = Font(color=ExportManager.COLORS['lunch_font'], bold=True)

        lunch_fills = [lunch_a_fill, lunch_b_fill, lunch_c_fill, lunch_d_fill]

        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_alignment
            cell.border = border

        for row_idx, row in enumerate(ws.iter_rows(min_row=2), start=2):
            for cell in row:
                cell.border = border
                cell.alignment = Alignment(horizontal="center", vertical="center")
                if row_idx % 2 == 0:
                    cell.fill = even_row_fill
                if cell.value and "Lunch Break" in str(cell.value):
                    if lunch_option >= 0 and lunch_option < len(lunch_fills):
                        cell.fill = lunch_fills[lunch_option]
                    else:
                        cell.fill = PatternFill(start_color=ExportManager.COLORS['lunch_bg'], 
                                               end_color=ExportManager.COLORS['lunch_bg'], 
                                               fill_type="solid")
                    cell.font = lunch_font

        for column in ws.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)
            for cell in column:
                try:
                    if cell.value:
                        cell_length = len(str(cell.value))
                        if cell_length > max_length:
                            max_length = min(cell_length, 50)
                except:
                    pass
            adjusted_width = max(max_length + 2, 12)
            ws.column_dimensions[column_letter].width = adjusted_width
        ws.freeze_panes = 'A2'

    @staticmethod
    def export_all_from_schedule(schedule_data: List[Dict], violations: Dict,
                                 conflicts: List[Dict], config: Dict,
                                 assignments: List[Dict] = None,
                                 base_dir: str = None) -> Dict[str, any]:
        """Export all schedules and conflict report directly from the schedule list.
        Uses the given base_dir (must exist)."""
        logger.info("=" * 60)
        logger.info("EXPORTING ALL SCHEDULES AND CONFLICT REPORT (from schedule data)")
        logger.info("=" * 60)
        
        if base_dir is None:
            raise ValueError("base_dir must be provided")
        
        ExportManager.ensure_export_dir(base_dir)

        results = {
            'room_schedules': [],
            'instructor_schedules': [],
            'section_schedules': [],
            'conflict_report': None,
            'export_timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Export room schedules
        logger.info("\n🏛️ Exporting Room Schedules...")
        results['room_schedules'] = ExportManager._export_room_schedules_from_data(schedule_data, config, base_dir)

        # Export instructor schedules
        logger.info("\n👨‍🏫 Exporting Instructor Schedules...")
        results['instructor_schedules'] = ExportManager._export_instructor_schedules_from_data(schedule_data, config, base_dir)

        # Export section schedules
        logger.info("\n📚 Exporting Section Schedules (WITH STAGGERED LUNCH)...")
        results['section_schedules'] = ExportManager._export_section_schedules_from_data(schedule_data, config, base_dir)

        # Export conflict report
        logger.info("\n⚠️ Exporting Conflict Report...")
        results['conflict_report'] = ExportManager._export_conflict_report_from_data(violations, conflicts, config, base_dir)

        logger.info("\n" + "=" * 60)
        logger.info("EXPORT COMPLETE!")
        logger.info(f"  - Room Schedules: {len(results['room_schedules'])} files")
        logger.info(f"  - Instructor Schedules: {len(results['instructor_schedules'])} files")
        logger.info(f"  - Section Schedules: {len(results['section_schedules'])} files")
        if results['conflict_report']:
            logger.info(f"  - Conflict Report: {results['conflict_report']}")
        else:
            logger.info("  - Conflict Report: No conflicts found")
        logger.info("=" * 60)
        return results

    @staticmethod
    def _export_room_schedules_from_data(schedule_data: List[Dict], config: Dict, base_dir: str) -> List[str]:
        if not pd or not openpyxl:
            return []
        exported_files = []
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        num_slots = config.get('num_time_slots', 26)
        time_slots = [ExportManager.time_slot_to_time(i) for i in range(num_slots)]

        # Group rooms by normalized name to avoid duplicates
        room_groups = {}
        for item in schedule_data:
            room = item['room']
            if room in ['Online', 'Gym']:
                continue
            key = room.strip().lower()
            if key not in room_groups:
                room_groups[key] = {'original': room, 'items': []}
            room_groups[key]['items'].append(item)

        for group_key, group in room_groups.items():
            room = group['original']
            room_items = group['items']
            grid = {}
            for day in range(len(days)):
                for slot in range(len(time_slots)):
                    grid[(day, slot)] = ""
            for item in room_items:
                for offset in range(item['duration_slots']):
                    slot = item['time_slot'] + offset
                    if slot < len(time_slots):
                        if grid[(item['day'], slot)] == "":
                            grid[(item['day'], slot)] = f"{item['subject_code']}\n{item['instructor']}\n{item['section']}"
            data = []
            for slot_idx, time in enumerate(time_slots):
                row = {'Time': time}
                for day_idx, day in enumerate(days):
                    row[day] = grid.get((day_idx, slot_idx), "")
                data.append(row)
            df = pd.DataFrame(data)
            safe_name = room.replace(' ', '_').replace('/', '_')
            filename = ExportManager.get_timestamp_filename(f"room_{safe_name}")
            filepath = os.path.join(base_dir, ExportManager.ROOM_SCHEDULE_DIR, filename)
            with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name=room[:31], index=False)
            workbook = openpyxl.load_workbook(filepath)
            ExportManager.apply_excel_styling(workbook, room[:31])
            workbook.save(filepath)
            exported_files.append(filepath)
            logger.info(f"Exported room schedule: {filepath}")
        return exported_files

    @staticmethod
    def _export_instructor_schedules_from_data(schedule_data: List[Dict], config: Dict, base_dir: str) -> List[str]:
        if not pd or not openpyxl:
            return []
        exported_files = []
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        num_slots = config.get('num_time_slots', 26)
        time_slots = [ExportManager.time_slot_to_time(i) for i in range(num_slots)]

        # Group instructors by normalized name
        instructor_groups = {}
        for item in schedule_data:
            key = item['instructor'].strip().lower()
            if key not in instructor_groups:
                instructor_groups[key] = {'original': item['instructor'], 'items': []}
            instructor_groups[key]['items'].append(item)

        for group_key, group in instructor_groups.items():
            instructor = group['original']
            inst_items = group['items']
            grid = {}
            for day in range(len(days)):
                for slot in range(len(time_slots)):
                    grid[(day, slot)] = ""
            for item in inst_items:
                room_display = "Online" if item['room'] == "Online" else item['room']
                room_display = "Gym" if item['room'] == "Gym" else room_display
                for offset in range(item['duration_slots']):
                    slot = item['time_slot'] + offset
                    if slot < len(time_slots):
                        if grid[(item['day'], slot)] == "":
                            grid[(item['day'], slot)] = f"{item['subject_code']}\n{item['section']}\n{room_display}"
            data = []
            for slot_idx, time in enumerate(time_slots):
                row = {'Time': time}
                for day_idx, day in enumerate(days):
                    row[day] = grid.get((day_idx, slot_idx), "")
                data.append(row)
            df = pd.DataFrame(data)
            safe_name = instructor.replace(' ', '_').replace('.', '')
            filename = ExportManager.get_timestamp_filename(f"instructor_{safe_name}")
            filepath = os.path.join(base_dir, ExportManager.INSTRUCTOR_SCHEDULE_DIR, filename)
            with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name=instructor[:31], index=False)
            workbook = openpyxl.load_workbook(filepath)
            ExportManager.apply_excel_styling(workbook, instructor[:31])
            workbook.save(filepath)
            exported_files.append(filepath)
            logger.info(f"Exported instructor schedule: {filepath}")
        return exported_files

    @staticmethod
    def _export_section_schedules_from_data(schedule_data: List[Dict], config: Dict, base_dir: str) -> List[str]:
        if not pd or not openpyxl:
            return []
        exported_files = []
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        num_slots = config.get('num_time_slots', 26)
        time_slots = [ExportManager.time_slot_to_time(i) for i in range(num_slots)]

        # Group sections by normalized name
        section_groups = {}
        for item in schedule_data:
            key = item['section'].strip().lower()
            if key not in section_groups:
                section_groups[key] = {'original': item['section'], 'items': []}
            section_groups[key]['items'].append(item)

        section_lunch = {}
        for item in schedule_data:
            sec_key = item['section'].strip().lower()
            if sec_key not in section_lunch:
                section_lunch[sec_key] = item.get('lunch_option', 0)

        for group_key, group in section_groups.items():
            section = group['original']
            sec_items = group['items']
            lunch_option = section_lunch.get(group_key, 0)
            lunch_info = ExportManager.get_lunch_info(lunch_option)
            lunch_slots = ExportManager.get_lunch_slots(lunch_option)
            buffer_slots = [lunch_info['end']] if lunch_info['end'] < num_slots else []
            full_lunch_slots = lunch_slots + buffer_slots

            grid = {}
            for day in range(len(days)):
                for slot in range(len(time_slots)):
                    grid[(day, slot)] = ""

            for item in sec_items:
                room_display = "Online" if item['room'] == "Online" else item['room']
                room_display = "Gym" if item['room'] == "Gym" else room_display
                for offset in range(item['duration_slots']):
                    slot = item['time_slot'] + offset
                    if slot < len(time_slots):
                        if grid[(item['day'], slot)] != "":
                            logger.warning(f"Overlap in section {section} at {days[item['day']]} slot {slot} – this should not happen.")
                        grid[(item['day'], slot)] = f"{item['subject_code']}\n{item['instructor']}\n{room_display}"

            for day in range(len(days)):
                for slot in full_lunch_slots:
                    if slot < len(time_slots):
                        if day == 0:
                            grid[(day, slot)] = f"Lunch Break\n{lunch_info['label']}"
                        else:
                            grid[(day, slot)] = "Lunch Break"

            data = []
            for slot_idx, time in enumerate(time_slots):
                row = {'Time': time}
                for day_idx, day in enumerate(days):
                    row[day] = grid.get((day_idx, slot_idx), "")
                data.append(row)

            df = pd.DataFrame(data)
            safe_section = section.replace(' ', '_').replace('/', '_')
            filename = ExportManager.get_timestamp_filename(f"section_{safe_section}")
            filepath = os.path.join(base_dir, ExportManager.SECTION_SCHEDULE_DIR, filename)
            with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name=f'Section {section}', index=False)
            workbook = openpyxl.load_workbook(filepath)
            ExportManager.apply_excel_styling(workbook, f'Section {section}', lunch_option=lunch_option)
            workbook.save(filepath)
            exported_files.append(filepath)
            logger.info(f"Exported section schedule: {filepath}")

        return exported_files

    @staticmethod
    def _export_conflict_report_from_data(violations: Dict, conflicts: List[Dict], config: Dict, base_dir: str) -> Optional[str]:
        if not pd or not openpyxl:
            logger.warning("pandas/openpyxl not available; cannot export conflict report.")
            return None

        rows = []
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']

        for vtype, count in violations.items():
            if count > 0:
                rows.append({
                    'Instructor': 'N/A',
                    'Section': 'N/A',
                    'Subject Code': 'N/A',
                    'Duration Hours': 'N/A',
                    'Room Type': 'N/A',
                    'Day': 'N/A',
                    'Time Slot': 'N/A',
                    'Conflict Type': vtype,
                    'Description': f'{count} occurrence(s)'
                })

        for conf in conflicts:
            gene = conf.get('gene')
            if gene is not None:
                instructor = gene.instructor
                section = gene.section
                subject_code = gene.subject_code
                duration_hours = gene.duration_hours
                room_type = gene.room_id
                day = days[gene.day_index] if 0 <= gene.day_index < len(days) else f"Day {gene.day_index}"
                time_slot = ExportManager.time_slot_to_time(gene.time_slot_index)
            else:
                instructor = 'N/A'
                section = conf.get('section', 'N/A')
                subject_code = conf.get('subject', 'N/A')
                duration_hours = 'N/A'
                room_type = 'N/A'
                day = 'N/A'
                time_slot = 'N/A'
            conflict_type = conf.get('type', 'Unknown')
            description = conf.get('msg', '')
            rows.append({
                'Instructor': instructor,
                'Section': section,
                'Subject Code': subject_code,
                'Duration Hours': duration_hours,
                'Room Type': room_type,
                'Day': day,
                'Time Slot': time_slot,
                'Conflict Type': conflict_type,
                'Description': description
            })

        df = pd.DataFrame(rows)
        filename = ExportManager.get_timestamp_filename("conflict_report")
        filepath = os.path.join(base_dir, ExportManager.CONFLICT_REPORT_DIR, filename)
        with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Conflicts', index=False)
        workbook = openpyxl.load_workbook(filepath)
        ws = workbook['Conflicts']

        header_fill = PatternFill(start_color=ExportManager.COLORS['header_bg'], 
                                  end_color=ExportManager.COLORS['header_bg'], 
                                  fill_type="solid")
        header_font = Font(bold=True, color=ExportManager.COLORS['header_font'], size=11)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for column in ws.columns:
            max_length = 0
            col_letter = get_column_letter(column[0].column)
            for cell in column:
                try:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            ws.column_dimensions[col_letter].width = adjusted_width

        if not rows:
            ws.cell(row=2, column=1, value="No conflicts found. All constraints satisfied.")
            ws.cell(row=2, column=1).font = Font(bold=True, color="006600")
        else:
            overlap_fill = PatternFill(start_color=ExportManager.COLORS['overlap_bg'], 
                                       end_color=ExportManager.COLORS['overlap_bg'], 
                                       fill_type="solid")
            conflict_fill = PatternFill(start_color=ExportManager.COLORS['conflict_bg'], 
                                        end_color=ExportManager.COLORS['conflict_bg'], 
                                        fill_type="solid")

            for row_idx, row in enumerate(ws.iter_rows(min_row=2), start=2):
                conflict_type_cell = ws.cell(row=row_idx, column=8)
                if conflict_type_cell.value == 'overlap':
                    for cell in row:
                        cell.fill = overlap_fill
                else:
                    for cell in row:
                        cell.fill = conflict_fill

        workbook.save(filepath)
        logger.info(f"Exported conflict report: {filepath}")
        return filepath
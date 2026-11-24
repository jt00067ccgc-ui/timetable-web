"""
Academic Timetable Optimizer - Web Application
"""

import os
import json
import uuid
import logging
import time
import io
import base64
import zipfile
import shutil
import tempfile
import traceback
import gc
from datetime import datetime, timedelta

from flask import Flask, render_template, request, jsonify, session, send_file
from flask_cors import CORS
from flask_session import Session
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

import pandas as pd
import openpyxl
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key')
app.config['SESSION_TYPE'] = 'filesystem'
app.config['SESSION_FILE_DIR'] = './flask_session'
app.config['UPLOAD_FOLDER'] = './uploads'
app.config['EXPORT_FOLDER'] = './exports'
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['EXPORT_FOLDER'], exist_ok=True)
os.makedirs('./flask_session', exist_ok=True)
os.makedirs('./logs', exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/app.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

Session(app)
CORS(app)

from ga_engine import EnhancedGA, Chromosome, Gene
from io_utils import ImportValidator, ExportManager
from config import get_config

def validate_session():
    if 'user_id' not in session:
        session['user_id'] = str(uuid.uuid4())
        session['assignments'] = []
        session['assignment_count'] = 0
        session['results'] = None
        session['config'] = get_config(0)
        session['num_lecture_rooms'] = 14
        session['num_comlab_rooms'] = 3
        session['created_at'] = datetime.now().isoformat()
        session.modified = True
    return session

def save_uploaded_file(file):
    filename = secure_filename(file.filename)
    unique_filename = f"{uuid.uuid4().hex[:8]}_{filename}"
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
    file.save(filepath)
    return filepath

def get_file_extension(filename):
    return filename.rsplit('.', 1)[1].lower() if '.' in filename else ''

@app.route('/')
def index():
    validate_session()
    config = get_config(session.get('assignment_count', 0))
    return render_template('index.html', session=session, config=config)

@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint to verify server is running"""
    try:
        validate_session()
        return jsonify({
            'status': 'ok',
            'message': 'Server is running',
            'assignments_loaded': len(session.get('assignments', [])),
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/upload', methods=['POST'])
def upload_file():
    try:
        validate_session()
        if 'files' not in request.files:
            return jsonify({'error': 'No files uploaded'}), 400
        files = request.files.getlist('files')
        if not files or all(f.filename == '' for f in files):
            return jsonify({'error': 'No files selected'}), 400
        all_data = []
        for file in files:
            if file.filename == '':
                continue
            ext = get_file_extension(file.filename)
            if ext not in ['csv', 'xlsx', 'xls']:
                return jsonify({'error': f'Invalid file type: {file.filename}'}), 400
            filepath = save_uploaded_file(file)
            try:
                if ext == 'csv':
                    valid, msg, data = ImportValidator.validate_csv(filepath)
                else:
                    valid, msg, data = ImportValidator.validate_excel(filepath)
                if valid:
                    all_data.extend(data)
                else:
                    logger.warning(f"File {file.filename} validation failed: {msg}")
            except Exception as e:
                logger.error(f"Error processing {file.filename}: {e}")
            finally:
                try:
                    os.remove(filepath)
                except:
                    pass
        if not all_data:
            return jsonify({'error': 'No valid data found in uploaded files.'}), 400
        session['assignments'] = all_data
        session['assignment_count'] = len(all_data)
        session['config'] = get_config(len(all_data))
        session.modified = True
        return jsonify({
            'success': True,
            'message': f'Loaded {len(all_data)} assignments from {len(files)} files',
            'count': len(all_data),
            'assignments': all_data,
            'config': session['config']
        })
    except Exception as e:
        logger.error(f"Upload error: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/config/rooms', methods=['POST'])
def set_room_config():
    try:
        data = request.json
        lecture = int(data.get('lecture_rooms', 14))
        comlab = int(data.get('comlab_rooms', 3))

        if lecture < 1:
            lecture = 1
        if comlab < 1:
            comlab = 1

        session['num_lecture_rooms'] = lecture
        session['num_comlab_rooms'] = comlab
        session.modified = True

        logger.info(f"Room config updated: Lecture={lecture}, ComLab={comlab}")
        return jsonify({'success': True, 'lecture_rooms': lecture, 'comlab_rooms': comlab})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/schedule', methods=['POST'])
def generate_schedule():
    try:
        validate_session()
        data = request.json or {}
        assignments = session.get('assignments', [])
        if not assignments:
            return jsonify({'error': 'No assignments uploaded.'}), 400

        num_lecture_rooms = session.get('num_lecture_rooms', 14)
        num_comlab_rooms = session.get('num_comlab_rooms', 3)

        if num_lecture_rooms < 1:
            num_lecture_rooms = 1
        if num_comlab_rooms < 1:
            num_comlab_rooms = 1

        config = get_config(len(assignments))
        config['population_size'] = data.get('population_size', 100)
        config['generations'] = data.get('generations', 300)
        config['crossover_rate'] = data.get('crossover_rate', 0.85)
        config['mutation_rate'] = data.get('mutation_rate', 0.20)
        config['num_lecture_rooms'] = num_lecture_rooms
        config['num_comlab_rooms'] = num_comlab_rooms

        logger.info(f"Starting GA: pop={config['population_size']}, gen={config['generations']}")
        logger.info(f"Assignments: {len(assignments)}")

        start_time = time.time()
        generation_logs = []

        def progress_callback(gen, fitness, message, ga_type="[GA]"):
            generation_logs.append({'generation': gen, 'fitness': fitness, 'message': message})
            logger.info(f"{ga_type} Gen {gen}: Fitness={fitness:.2f} - {message}")

        try:
            # Force garbage collection before running GA to free memory
            gc.collect()
            logger.info("Running GA with EnhancedGA...")
            
            ga = EnhancedGA(assignments, config, progress_callback)
            best, hist, avg_hist, stats = ga.evolve()
            
        except MemoryError as me:
            logger.error(f"MemoryError: {me}")
            gc.collect()
            return jsonify({
                'error': 'Not enough memory. Try reducing population size (e.g., 50) or generations (e.g., 100).'
            }), 500
        except Exception as ga_error:
            logger.error(f"GA Error: {ga_error}")
            traceback.print_exc()
            return jsonify({'error': f'Genetic Algorithm error: {str(ga_error)}'}), 500

        execution_time = time.time() - start_time
        logger.info(f"GA completed in {execution_time:.2f}s")

        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        schedule = []
        for gene in best.genes:
            schedule.append({
                'instructor': gene.instructor,
                'section': gene.section,
                'subject_code': gene.subject_code,
                'day': gene.day_index,
                'day_name': days[gene.day_index] if 0 <= gene.day_index < 6 else f'Day {gene.day_index}',
                'time_slot': gene.time_slot_index,
                'room': gene.room_id,
                'duration_slots': gene.duration_slots,
                'duration_hours': gene.duration_hours,
                'lunch_option': gene.lunch_option,
                'requires_comlab': gene.requires_comlab
            })

        result = {
            'success': True,
            'fitness': float(best.fitness),
            'schedule': schedule,
            'violations': best.constraint_violations,
            'generation_logs': generation_logs[-20:],
            'conflicts': best.conflict_details,
            'stats': {
                'execution_time': execution_time,
                'generations_run': stats.get('generations_run', 0),
                'early_stopped': stats.get('early_stopped', False),
                'convergence_generation': stats.get('convergence_generation'),
                'population_size': stats.get('population_size', 0),
                'max_generations': stats.get('max_generations', 0),
                'num_assignments': len(assignments),
                'num_lecture_rooms': num_lecture_rooms,
                'num_comlab_rooms': num_comlab_rooms,
            },
            'config': config
        }
        session['results'] = result
        session.modified = True
        logger.info("Schedule generation successful")
        return jsonify(result)
    except Exception as e:
        logger.error(f"Schedule error: {e}")
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/export/excel', methods=['POST'])
def export_excel():
    try:
        results = session.get('results')
        assignments = session.get('assignments', [])
        config = session.get('config', get_config(0))
        if not results:
            return jsonify({'error': 'No schedule to export'}), 400

        schedule_data = results['schedule']
        violations = results.get('violations', {})
        conflicts = results.get('conflicts', [])

        temp_dir = tempfile.mkdtemp(prefix='timetable_export_', dir=app.config['EXPORT_FOLDER'])
        logger.info(f"Created temp export directory: {temp_dir}")

        try:
            ExportManager.export_all_from_schedule(
                schedule_data, violations, conflicts, config, assignments, base_dir=temp_dir
            )

            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
                for root, dirs, files in os.walk(temp_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.relpath(file_path, temp_dir)
                        zip_file.write(file_path, arcname)

            zip_buffer.seek(0)
            return send_file(
                zip_buffer,
                as_attachment=True,
                download_name=f'timetable_export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.zip',
                mimetype='application/zip'
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
            logger.info(f"Cleaned up temp export directory: {temp_dir}")

    except Exception as e:
        logger.error(f"Export Excel error: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/export/image', methods=['POST'])
def export_image():
    try:
        results = session.get('results')
        if not results:
            return jsonify({'error': 'No schedule to export'}), 400
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        num_slots = 26
        time_labels = [f"{7 + slot//2}:{30*(slot%2):02d}" for slot in range(num_slots)]
        grid = {}
        for g in results['schedule']:
            key = (g['day'], g['time_slot'])
            grid[key] = g
        df_data = {day: [''] * num_slots for day in days}
        lunch_slots_default = [9, 10]
        for slot in range(num_slots):
            for day_idx, day in enumerate(days):
                key = (day_idx, slot)
                if key in grid:
                    g = grid[key]
                    df_data[day][slot] = f"{g['subject_code']}\n{g['instructor']}\n({g['room']})"
                else:
                    if slot in lunch_slots_default:
                        df_data[day][slot] = 'LUNCH'
                    else:
                        df_data[day][slot] = ''
        df = pd.DataFrame(df_data, index=time_labels)
        fig, ax = plt.subplots(figsize=(14, 10))
        ax.axis('tight')
        ax.axis('off')
        table = ax.table(cellText=df.values, rowLabels=df.index, colLabels=df.columns,
                         cellLoc='center', loc='center')
        table.auto_set_font_size(False)
        table.set_fontsize(9)
        table.scale(1.2, 1.5)
        for (i, j), cell in table.get_celld().items():
            if i == 0 or j == -1:
                cell.set_facecolor('#1a3a5c')
                cell.set_text_props(color='white', fontweight='bold')
            elif j >= 0 and i > 0:
                val = df.iloc[i-1, j]
                if val != '' and val != 'LUNCH':
                    cell.set_facecolor('#dbeafe')
                elif val == 'LUNCH':
                    cell.set_facecolor('#fef3c7')
                    cell.set_text_props(fontweight='bold')
        buf = io.BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight', dpi=150)
        buf.seek(0)
        image_base64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        plt.close(fig)
        return jsonify({'success': True, 'image': image_base64})
    except Exception as e:
        logger.error(f"Export image error: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/download/<path:filename>')
def download_file(filename):
    try:
        for root, dirs, files in os.walk(app.config['EXPORT_FOLDER']):
            if filename in files:
                filepath = os.path.join(root, filename)
                return send_file(filepath, as_attachment=True, download_name=filename)
        return jsonify({'error': 'File not found'}), 404
    except Exception as e:
        logger.error(f"Download error: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/clear', methods=['POST'])
def clear_data():
    try:
        session.clear()
        session['user_id'] = str(uuid.uuid4())
        session['assignments'] = []
        session['assignment_count'] = 0
        session['results'] = None
        session['config'] = get_config(0)
        session['num_lecture_rooms'] = 14
        session['num_comlab_rooms'] = 3
        session['created_at'] = datetime.now().isoformat()
        session.modified = True
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=False, host='0.0.0.0', port=5000)
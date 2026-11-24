"""
Input/Output utilities with enhanced Excel styling and 30-minute time slots.
WITH STAGGERED LUNCH BREAKS - each section has its own lunch break.
Supports multi-sheet Excel import: each sheet = one section.
UPDATED: Room schedules exported into subfolders: Lecture, ComLab, ScienceLab, Gym.
UPDATED: Program name from Excel filename.
UPDATED: Year level from sheet name.
UPDATED: Proper folder structure: Program Name -> Year Level.
FIXED: Room type normalization - "Computer Laboratory" -> "ComLab".
FIXED: Duration hours are respected - cells merged correctly across multiple slots.
UPDATED: Subject colors - each subject gets a unique color in schedules.
UPDATED: Conflict report now shows detailed reason for unscheduled subjects.
"""

import os
import csv
import logging
import re
import hashlib
from datetime import datetime
from typing import List, Dict, Tuple, Optional
from collections import defaultdict

try:
    import pandas as pd
    import openpyxl
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    pd = None
    openpyxl = None

logger = logging.getLogger(__name__)

# ============ GLOBAL VARIABLES ============
_subject_instructors = {}
_instructor_preferences = {}
_instructor_file_loaded = False

# ============ ROOM TYPE MAPPING ============
ROOM_TYPE_MAP = {
    'computer laboratory': 'ComLab',
    'computer lab': 'ComLab',
    'computer laboratory (comlab)': 'ComLab',
    'comlab': 'ComLab',
    'science laboratory': 'ScienceLab',
    'science lab': 'ScienceLab',
    'science lab (scilab)': 'ScienceLab',
    'sciencelab': 'ScienceLab',
    'scilab': 'ScienceLab',
    'lecture': 'Lecture',
    'lecture room': 'Lecture',
    'gym': 'Gym',
}

def normalize_room_type(room_type: str) -> str:
    if room_type is None or (pd is not None and pd.isna(room_type)):
        return 'Lecture'
    value = re.sub(r'\s+', ' ', str(room_type)).strip()
    if not value:
        return 'Lecture'
    normalized = ROOM_TYPE_MAP.get(value.casefold())
    if normalized:
        return normalized
    if value.casefold() in ('online', 'virtual'):
        return 'Lecture'
    return value

def extract_room_types(file_paths: List[str]) -> List[str]:
    if pd is None:
        raise ImportError("pandas is required for Excel import")

    room_types = set()
    for file_path in file_paths:
        try:
            sheets = pd.read_excel(file_path, sheet_name=None, dtype=str)
        except Exception as exc:
            raise ValueError(f"Cannot read schedule file {os.path.basename(file_path)}: {exc}")

        for df in sheets.values():
            df.columns = [str(column).strip() for column in df.columns]
            if 'Subject Code' not in df.columns or 'Duration Hours' not in df.columns:
                continue
            df = df.dropna(subset=['Subject Code', 'Duration Hours'])
            df = df[df['Subject Code'].str.strip() != '']
            if df.empty:
                continue

            room_column = next(
                (column for column in df.columns if column.casefold() == 'room type'),
                None,
            )
            if room_column is None:
                room_types.add('Lecture')
                continue

            for value in df[room_column]:
                room_types.add(normalize_room_type(value))

    if not room_types:
        room_types.add('Lecture')
    return sorted(room_types, key=str.casefold)

# ============ INSTRUCTOR FILE LOADING ============
def load_instructor_file(file_path: str) -> Tuple[Dict, Dict, bool]:
    global _subject_instructors, _instructor_preferences, _instructor_file_loaded
    
    if pd is None:
        raise ImportError("pandas is required for Excel import")

    try:
        df_inst = pd.read_excel(file_path, dtype=str)
    except Exception as e:
        raise ValueError(f"Cannot read instructor file: {str(e)}")
    
    if df_inst.empty:
        raise ValueError("Instructor file is empty!")
    
    available_cols = list(df_inst.columns)
    logger.info(f"Available columns in instructor file: {available_cols}")
    
    instructor_col = None
    for col in available_cols:
        col_lower = col.strip().lower()
        if col_lower in ['instructor', 'instructors', 'instructor name', 'teacher', 'professor']:
            instructor_col = col
            break
    
    if instructor_col is None:
        raise ValueError(f"No 'Instructor' column found. Available columns: {', '.join(available_cols)}")
    
    teach_col = None
    for col in available_cols:
        col_lower = col.strip().lower()
        if col_lower in ['can teach', 'subject code', 'subject', 'subjects', 'teach']:
            teach_col = col
            break
    
    if teach_col is None:
        raise ValueError(f"No 'Can Teach' column found. Available columns: {', '.join(available_cols)}")
    
    pref_col = None
    for col in available_cols:
        col_lower = col.strip().lower()
        if col_lower in ['preferred days', 'preferred day', 'pref day', 'day', 'days']:
            pref_col = col
            break
    
    df_inst = df_inst.dropna(subset=[teach_col])
    df_inst = df_inst[df_inst[teach_col].str.strip() != '']
    df_inst = df_inst[df_inst[instructor_col].notna()]
    df_inst = df_inst[df_inst[instructor_col].str.strip() != '']
    df_inst = df_inst[~df_inst[instructor_col].str.contains(r'^[A-Z]+\s+\d+-\d+$', na=False)]
    
    if df_inst.empty:
        raise ValueError("No valid instructor data found after cleaning!")
    
    logger.info(f"Found {len(df_inst)} instructor rows")

    subject_instructors = {}
    instructor_preferences = {}
    
    day_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
    day_to_index = {d: i for i, d in enumerate(day_names)}

    for _, row in df_inst.iterrows():
        instructor = str(row[instructor_col]).strip()
        can_teach = str(row[teach_col]).strip()
        pref_str = str(row[pref_col]).strip() if pref_col and pref_col in row else ''
        
        subjects = re.split(r'[,;]\s*|\s+', can_teach)
        subjects = [s.strip() for s in subjects if s.strip()]
        
        for subject in subjects:
            if subject not in subject_instructors:
                subject_instructors[subject] = []
            if instructor not in subject_instructors[subject]:
                subject_instructors[subject].append(instructor)
        
        preferred_days = []
        if pref_str:
            days = re.split(r'[,;]\s*|\s+', pref_str)
            for day in days:
                day = day.strip()
                if day in day_to_index:
                    preferred_days.append(day_to_index[day])
        
        if preferred_days:
            instructor_preferences[instructor] = preferred_days
    
    _subject_instructors = subject_instructors
    _instructor_preferences = instructor_preferences
    _instructor_file_loaded = True
    
    return subject_instructors, instructor_preferences, True

# ============ SECTION FILES LOADING ============
def get_program_name_from_filename(filename: str) -> str:
    name = os.path.splitext(os.path.basename(filename))[0]
    name = re.sub(r'^(BS[-_\s]?|BS\s+)', '', name, flags=re.IGNORECASE)
    name = re.sub(r'^BSCS[-_\s]?', '', name, flags=re.IGNORECASE)
    name = name.replace('_', ' ').replace('-', ' ')
    name = ' '.join(name.split())
    if not name:
        name = os.path.splitext(os.path.basename(filename))[0]
    return name.upper()

def get_year_from_sheet_name(sheet_name: str) -> str:
    sheet = sheet_name.strip()
    year_map = {
        '1st': '1st Year', '2nd': '2nd Year', '3rd': '3rd Year', '4th': '4th Year',
        'first': '1st Year', 'second': '2nd Year', 'third': '3rd Year', 'fourth': '4th Year',
        '1': '1st Year', '2': '2nd Year', '3': '3rd Year', '4': '4th Year',
        '1st year': '1st Year', '2nd year': '2nd Year', '3rd year': '3rd Year', '4th year': '4th Year',
        'year 1': '1st Year', 'year 2': '2nd Year', 'year 3': '3rd Year', 'year 4': '4th Year',
    }
    sheet_lower = sheet.lower()
    for key, value in year_map.items():
        if key in sheet_lower:
            return value
    digits = re.findall(r'\d', sheet)
    for d in digits:
        if d in ['1', '2', '3', '4']:
            year_num = int(d)
            suffix = "st" if year_num == 1 else "nd" if year_num == 2 else "rd" if year_num == 3 else "th"
            return f"{year_num}{suffix} Year"
    return sheet

def load_section_files(file_paths: List[str]) -> List[Dict]:
    global _subject_instructors, _instructor_preferences, _instructor_file_loaded
    
    if not _instructor_file_loaded:
        raise ValueError("Please load an instructor file first!")
    
    if pd is None:
        raise ImportError("pandas is required for Excel import")

    all_assignments = []
    
    for file_path in file_paths:
        program_name = get_program_name_from_filename(file_path)
        logger.info(f"Loading program: {program_name} from {os.path.basename(file_path)}")
        
        try:
            all_sheets = pd.read_excel(file_path, sheet_name=None, dtype=str)
            
            for sheet_name, df in all_sheets.items():
                df.columns = [str(column).strip() for column in df.columns]
                year_level = get_year_from_sheet_name(sheet_name)
                logger.info(f"  Sheet: '{sheet_name}' -> Year: {year_level}")
                
                if 'Subject Code' not in df.columns or 'Duration Hours' not in df.columns:
                    logger.warning(f"Sheet '{sheet_name}' missing required columns. Skipping.")
                    continue
                
                df = df.dropna(subset=['Subject Code', 'Duration Hours'])
                df = df[df['Subject Code'].str.strip() != '']
                
                for _, row in df.iterrows():
                    subj = str(row['Subject Code']).strip()
                    dur = float(row['Duration Hours'])
                    desc = str(row.get('Description', '')).strip() if 'Description' in row else ''
                    
                    room_type_raw = row.get('Room Type', 'Lecture')
                    room_type = normalize_room_type(room_type_raw)
                    
                    section = str(row.get('Section', year_level)).strip()
                    if not section:
                        section = year_level
                    
                    eligible_instructors = _subject_instructors.get(subj, [])
                    if not eligible_instructors:
                        logger.warning(f"No instructor found for subject: {subj} in {program_name} - {year_level}")
                    
                    all_assignments.append({
                        'section': section,
                        'subject_code': subj,
                        'description': desc,
                        'duration_hours': dur,
                        'room_type': room_type,
                        'requires_comlab': room_type == 'ComLab',
                        'requires_sciencelab': room_type == 'ScienceLab',
                        'eligible_instructors': eligible_instructors,
                        'instructor_preferences': _instructor_preferences,
                        'program_name': program_name,
                        'year_level': year_level,
                        'source_file': os.path.basename(file_path),
                    })
                    
        except Exception as e:
            logger.error(f"Error loading {file_path}: {e}")
            raise ValueError(f"Error loading {os.path.basename(file_path)}: {str(e)}")
    
    if not all_assignments:
        raise ValueError("No assignments loaded from section files!")
    
    logger.info(f"Total assignments loaded: {len(all_assignments)}")
    return all_assignments

def get_instructor_file_status() -> bool:
    return _instructor_file_loaded

# ============ IMPORT VALIDATORS ============
class ImportValidator:
    REQUIRED_COLUMNS = ['Instructor Name', 'Subject Code', 'Duration Hours']
    OPTIONAL_COLUMNS = ['Preferred Days', 'Room Type', 'Section']
    VALID_ROOM_TYPES = ['Lecture', 'ComLab', 'ScienceLab', 'Gym']
    VALID_DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
    VALID_DURATIONS = [1, 1.5, 2, 3, 4, 5, 6]
    
    @staticmethod
    def _normalize_room_type(room_type: str) -> str:
        return normalize_room_type(room_type)
    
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
                    instructor_val = row.get('Instructor Name', '')
                    if not str(instructor_val).strip():
                        errors.append(f"Row {idx}: Instructor Name is empty")
                        continue
                    
                    subject_val = row.get('Subject Code', '')
                    if not str(subject_val).strip():
                        errors.append(f"Row {idx}: Subject Code is empty")
                        continue
                    
                    section = str(row.get('Section', '')).strip() or 'Default'
                    
                    duration_str = str(row.get('Duration Hours', '')).strip()
                    try:
                        duration = float(duration_str)
                        if duration not in ImportValidator.VALID_DURATIONS:
                            errors.append(f"Row {idx}: Duration Hours must be 1, 1.5, 2, 3, 4, 5, or 6 (got {duration})")
                            continue
                    except ValueError:
                        errors.append(f"Row {idx}: Duration Hours must be a number")
                        continue
                    
                    pref_str = str(row.get('Preferred Days', '')).strip()
                    preferred_days = ImportValidator._parse_preferred_days(pref_str)
                    
                    room_type_raw = str(row.get('Room Type', 'Lecture')).strip()
                    room_type = normalize_room_type(room_type_raw)
                    
                    parsed_data.append({
                        'instructor': str(instructor_val).strip(),
                        'section': section,
                        'subject_code': str(subject_val).strip(),
                        'preferred_days': preferred_days,
                        'duration_hours': duration,
                        'room_type': room_type,
                        'requires_comlab': room_type == 'ComLab',
                        'requires_sciencelab': room_type == 'ScienceLab',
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
                df.columns = [str(col).strip() for col in df.columns]
                has_section_col = 'Section' in df.columns
                missing = [col for col in ImportValidator.REQUIRED_COLUMNS 
                          if col not in df.columns]
                if missing:
                    errors.append(f"Sheet '{sheet_name}' missing columns: {', '.join(missing)}")
                    continue
                for idx, row in df.iterrows():
                    row_num = idx + 2
                    
                    instructor_val = row.get('Instructor Name')
                    if pd.isna(instructor_val) or str(instructor_val).strip() == '':
                        errors.append(f"Sheet '{sheet_name}', Row {row_num}: Instructor Name is empty")
                        continue
                    
                    subject_val = row.get('Subject Code')
                    if pd.isna(subject_val) or str(subject_val).strip() == '':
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
                        room_type = normalize_room_type(str(room_val))
                    
                    parsed_data.append({
                        'instructor': str(instructor_val).strip(),
                        'section': section,
                        'subject_code': str(subject_val).strip(),
                        'preferred_days': preferred_days,
                        'duration_hours': duration,
                        'room_type': room_type,
                        'requires_comlab': room_type == 'ComLab',
                        'requires_sciencelab': room_type == 'ScienceLab',
                    })
            if errors:
                return False, "\n".join(errors[:20]), []
            if not parsed_data:
                return False, "No valid data found in any sheet", []
            return True, "", parsed_data
        except Exception as e:
            return False, f"Error: {str(e)}", []

# ============ EXPORT MANAGER ============
class ExportManager:
    EXPORT_DIR = "exports"
    ROOM_SCHEDULE_DIR = "room_schedules"
    INSTRUCTOR_SCHEDULE_DIR = "instructor_schedules"
    PROGRAM_SCHEDULE_ROOT = "program_schedules"
    CONFLICT_REPORT_DIR = "conflict_reports"
    
    ROOM_SUBFOLDERS = {
        'Lecture': 'Lecture',
        'ComLab': 'ComLab',
        'ScienceLab': 'ScienceLab',
        'Gym': 'Gym',
    }

    @staticmethod
    def room_type_folder(room_type: str) -> str:
        if room_type in ExportManager.ROOM_SUBFOLDERS:
            return ExportManager.ROOM_SUBFOLDERS[room_type]
        slug = re.sub(r'[^A-Za-z0-9_-]+', '_', room_type).strip('_-')[:40] or 'RoomType'
        suffix = hashlib.sha256(room_type.encode('utf-8')).hexdigest()[:8]
        return f'Custom_{slug}_{suffix}'
    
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
    
    # ============ SUBJECT COLOR PALETTE ============
    SUBJECT_COLORS = [
        'FF6B6B',  # Red
        '4ECDC4',  # Teal
        '45B7D1',  # Sky Blue
        'FFA07A',  # Light Salmon
        '98D8C8',  # Mint
        'F7DC6F',  # Yellow
        'BB8FCE',  # Purple
        '85C1E9',  # Light Blue
        'F8C471',  # Orange
        '82E0AA',  # Green
        'F1948A',  # Pink
        '85929E',  # Gray
        '73C6B6',  # Sea Green
        'E59866',  # Dark Orange
        'AF7AC5',  # Amethyst
        '5DADE2',  # Blue
        '58D68D',  # Emerald
        'F4D03F',  # Gold
        'EB984E',  # Peach
        'A3E4D7',  # Light Teal
        'FADBD8',  # Rose
        'D5F5E3',  # Pale Green
        'D6EAF8',  # Pale Blue
        'FCF3CF',  # Pale Yellow
        'EBDEF0',  # Pale Purple
    ]
    
    LUNCH_OPTIONS = [
        {'start': 9, 'end': 11, 'label': '11:30 AM - 12:30 PM', 'color': 'lunch_a_bg'},
        {'start': 8, 'end': 10, 'label': '11:00 AM - 12:00 NN', 'color': 'lunch_b_bg'},
        {'start': 10, 'end': 12, 'label': '12:00 NN - 1:00 PM', 'color': 'lunch_c_bg'},
        {'start': 11, 'end': 13, 'label': '12:30 PM - 1:30 PM', 'color': 'lunch_d_bg'},
    ]
    
    @staticmethod
    def ensure_export_dir():
        subdirs = [
            ExportManager.EXPORT_DIR,
            os.path.join(ExportManager.EXPORT_DIR, ExportManager.ROOM_SCHEDULE_DIR),
            os.path.join(ExportManager.EXPORT_DIR, ExportManager.INSTRUCTOR_SCHEDULE_DIR),
            os.path.join(ExportManager.EXPORT_DIR, ExportManager.PROGRAM_SCHEDULE_ROOT),
            os.path.join(ExportManager.EXPORT_DIR, ExportManager.CONFLICT_REPORT_DIR),
        ]
        for room_type in ExportManager.ROOM_SUBFOLDERS.values():
            subdir = os.path.join(ExportManager.EXPORT_DIR, ExportManager.ROOM_SCHEDULE_DIR, room_type)
            subdirs.append(subdir)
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
        
        # Header
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_alignment
            cell.border = border
        
        # Data rows - apply alternating rows and lunch colors
        for row_idx, row in enumerate(ws.iter_rows(min_row=2), start=2):
            for cell in row:
                cell.border = border
                cell.alignment = Alignment(horizontal="center", vertical="center")
                if row_idx % 2 == 0:
                    cell.fill = even_row_fill
                if cell.value and "Lunch Break" in str(cell.value):
                    if 0 <= lunch_option < len(lunch_fills):
                        cell.fill = lunch_fills[lunch_option]
                    else:
                        cell.fill = PatternFill(start_color=ExportManager.COLORS['lunch_bg'], 
                                               end_color=ExportManager.COLORS['lunch_bg'], 
                                               fill_type="solid")
                    cell.font = lunch_font
        
        # Column widths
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
    
    # ============ MERGE BLOCKS WITH SUBJECT COLORS ============
    @staticmethod
    def _merge_blocks(ws, grid, days, time_slots, subject_colors=None, column_offset=2):
        """
        Merge cells for each block in the grid and apply subject colors.
        grid: dict with keys (day_index, slot_index) -> block info with 'start_slot', 'duration', 'subject'
        """
        for day_idx, day in enumerate(days):
            col_idx = day_idx + column_offset
            col_letter = get_column_letter(col_idx)
            
            # Find all blocks for this day
            blocks = []
            for slot_idx in range(len(time_slots)):
                cell = grid.get((day_idx, slot_idx))
                if cell and slot_idx == cell.get('start_slot'):
                    blocks.append(cell)
            
            # Merge each block
            for block in blocks:
                start_slot = block['start_slot']
                duration = block['duration']
                end_slot = start_slot + duration - 1
                if duration > 1:
                    start_row = start_slot + 2  # row index: header row 1, data starts at row 2
                    end_row = end_slot + 2
                    ws.merge_cells(f"{col_letter}{start_row}:{col_letter}{end_row}")
                    merged_cell = ws.cell(row=start_row, column=col_idx)
                    merged_cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
                    
                    # Apply subject color if available
                    if subject_colors and block.get('subject'):
                        color = subject_colors.get(block['subject'])
                        if color:
                            fill = PatternFill(start_color=color, end_color=color, fill_type="solid")
                            merged_cell.fill = fill
                else:
                    # Single cell block - apply color directly
                    row = start_slot + 2
                    cell = ws.cell(row=row, column=col_idx)
                    if subject_colors and block.get('subject'):
                        color = subject_colors.get(block['subject'])
                        if color:
                            fill = PatternFill(start_color=color, end_color=color, fill_type="solid")
                            cell.fill = fill
    
    # ============ EXPORT ROOM SCHEDULES ============
    @staticmethod
    def export_room_schedules(chromosome, config: Dict) -> List[str]:
        if not pd or not openpyxl:
            return []
        ExportManager.ensure_export_dir()
        exported_files = []
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        num_slots = config.get('num_time_slots', 26)
        time_slots = [ExportManager.time_slot_to_time(i) for i in range(num_slots)]
        
        # Group genes by room
        room_genes = defaultdict(list)
        for gene in chromosome.genes:
            room_genes[gene.room_id].append(gene)
        
        rooms_by_type = defaultdict(list)
        for room_id, genes in room_genes.items():
            room_type = getattr(genes[0], 'room_type', 'Lecture')
            rooms_by_type[room_type].append(room_id)
        
        for room_type, room_list in rooms_by_type.items():
            subfolder = os.path.join(
                ExportManager.EXPORT_DIR,
                ExportManager.ROOM_SCHEDULE_DIR,
                ExportManager.room_type_folder(room_type),
            )
            os.makedirs(subfolder, exist_ok=True)
            
            for room in sorted(room_list):
                genes = room_genes[room]
                
                grid = {}
                for day in range(len(days)):
                    for slot in range(len(time_slots)):
                        grid[(day, slot)] = None
                
                # Subject colors for this room
                subject_colors = {}
                palette = ExportManager.SUBJECT_COLORS
                for gene in genes:
                    if gene.subject_code not in subject_colors:
                        subject_colors[gene.subject_code] = palette[len(subject_colors) % len(palette)]
                
                # Fill grid with genes
                for gene in genes:
                    slots_free = True
                    for offset in range(gene.duration_slots):
                        slot = gene.time_slot_index + offset
                        if slot < len(time_slots):
                            if grid[(gene.day_index, slot)] is not None:
                                slots_free = False
                                break
                    
                    if slots_free:
                        for offset in range(gene.duration_slots):
                            slot = gene.time_slot_index + offset
                            if slot < len(time_slots):
                                grid[(gene.day_index, slot)] = {
                                    'subject': gene.subject_code,
                                    'instructor': gene.instructor,
                                    'section': gene.section,
                                    'start_slot': gene.time_slot_index,
                                    'duration': gene.duration_slots,
                                }
                
                # Build data frame
                data = []
                for slot_idx, time in enumerate(time_slots):
                    row = {'Time': time}
                    for day_idx, day in enumerate(days):
                        cell = grid.get((day_idx, slot_idx))
                        if cell and slot_idx == cell['start_slot']:
                            text = f"{cell['subject']}\n{cell['instructor']}\n{cell['section']}"
                            row[day] = text
                        else:
                            row[day] = ''
                    data.append(row)
                
                df = pd.DataFrame(data)
                filename = ExportManager.get_timestamp_filename(f"room_{room}")
                filepath = os.path.join(subfolder, filename)
                
                with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
                    df.to_excel(writer, sheet_name=f'Room {room}', index=False)
                
                workbook = openpyxl.load_workbook(filepath)
                ws = workbook[f'Room {room}']
                
                # Apply styling first (headers, borders, alternating rows)
                ExportManager.apply_excel_styling(workbook, f'Room {room}', lunch_option=-1)
                
                # Then merge blocks and apply subject colors
                ExportManager._merge_blocks(ws, grid, days, time_slots, subject_colors, column_offset=2)
                
                workbook.save(filepath)
                exported_files.append(filepath)
                logger.info(f"Exported room schedule: {filepath}")
        
        return exported_files
    
    # ============ EXPORT INSTRUCTOR SCHEDULES ============
    @staticmethod
    def export_instructor_schedules(chromosome, config: Dict) -> List[str]:
        if not pd or not openpyxl:
            return []
        ExportManager.ensure_export_dir()
        exported_files = []
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        num_slots = config.get('num_time_slots', 26)
        time_slots = [ExportManager.time_slot_to_time(i) for i in range(num_slots)]
        
        instructors = sorted(set(g.instructor for g in chromosome.genes))
        
        for instructor in instructors:
            instructor_genes = [g for g in chromosome.genes if g.instructor == instructor]
            
            grid = {}
            for day in range(len(days)):
                for slot in range(len(time_slots)):
                    grid[(day, slot)] = None
            
            # Subject colors for this instructor
            subject_colors = {}
            palette = ExportManager.SUBJECT_COLORS
            for gene in instructor_genes:
                if gene.subject_code not in subject_colors:
                    subject_colors[gene.subject_code] = palette[len(subject_colors) % len(palette)]
            
            for gene in instructor_genes:
                room_display = "Online" if gene.room_id == "Online" else gene.room_id
                if gene.room_id.startswith('Gym'):
                    room_display = gene.room_id
                
                slots_free = True
                for offset in range(gene.duration_slots):
                    slot = gene.time_slot_index + offset
                    if slot < len(time_slots):
                        if grid[(gene.day_index, slot)] is not None:
                            slots_free = False
                            break
                
                if slots_free:
                    for offset in range(gene.duration_slots):
                        slot = gene.time_slot_index + offset
                        if slot < len(time_slots):
                            grid[(gene.day_index, slot)] = {
                                'subject': gene.subject_code,
                                'section': gene.section,
                                'room': room_display,
                                'start_slot': gene.time_slot_index,
                                'duration': gene.duration_slots,
                            }
            
            data = []
            for slot_idx, time in enumerate(time_slots):
                row = {'Time': time}
                for day_idx, day in enumerate(days):
                    cell = grid.get((day_idx, slot_idx))
                    if cell and slot_idx == cell['start_slot']:
                        text = f"{cell['subject']}\n{cell['section']}\n{cell['room']}"
                        row[day] = text
                    else:
                        row[day] = ''
                data.append(row)
            
            df = pd.DataFrame(data)
            safe_name = instructor.replace(' ', '_').replace('.', '')
            filename = ExportManager.get_timestamp_filename(f"instructor_{safe_name}")
            filepath = os.path.join(ExportManager.EXPORT_DIR, ExportManager.INSTRUCTOR_SCHEDULE_DIR, filename)
            
            with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name=instructor[:31], index=False)
            
            workbook = openpyxl.load_workbook(filepath)
            ws = workbook[instructor[:31]]
            
            ExportManager.apply_excel_styling(workbook, instructor[:31], lunch_option=-1)
            ExportManager._merge_blocks(ws, grid, days, time_slots, subject_colors, column_offset=2)
            
            workbook.save(filepath)
            exported_files.append(filepath)
            logger.info(f"Exported instructor schedule: {filepath}")
        
        return exported_files
    
    # ============ EXPORT SECTION SCHEDULES ============
    @staticmethod
    def export_section_schedules(chromosome, config: Dict) -> List[str]:
        if not pd or not openpyxl:
            return []
        ExportManager.ensure_export_dir()
        exported_files = []
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        num_slots = config.get('num_time_slots', 26)
        time_slots = [ExportManager.time_slot_to_time(i) for i in range(num_slots)]
        
        program_groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
        for gene in chromosome.genes:
            program = gene.program_name if gene.program_name else "Unknown Program"
            year = gene.year_level if gene.year_level else "Unknown Year"
            section = gene.section if gene.section else "Unknown Section"
            program_groups[program][year][section].append(gene)
        
        for program_name, year_dict in program_groups.items():
            for year_level, section_dict in year_dict.items():
                for section, genes in section_dict.items():
                    lunch_option = 0
                    for g in genes:
                        if hasattr(g, 'lunch_option'):
                            lunch_option = g.lunch_option
                            break
                    
                    lunch_info = ExportManager.get_lunch_info(lunch_option)
                    lunch_slots = ExportManager.get_lunch_slots(lunch_option)
                    buffer_slots = [lunch_info['end']] if lunch_info['end'] < num_slots else []
                    full_lunch_slots = lunch_slots + buffer_slots
                    
                    grid = {}
                    for day in range(len(days)):
                        for slot in range(len(time_slots)):
                            grid[(day, slot)] = None
                    
                    # Subject colors for this section
                    subject_colors = {}
                    palette = ExportManager.SUBJECT_COLORS
                    for gene in genes:
                        if gene.subject_code not in subject_colors:
                            subject_colors[gene.subject_code] = palette[len(subject_colors) % len(palette)]
                    
                    for gene in genes:
                        room_display = "Online" if gene.room_id == "Online" else gene.room_id
                        if gene.room_id.startswith('Gym'):
                            room_display = gene.room_id
                        
                        slots_free = True
                        for offset in range(gene.duration_slots):
                            slot = gene.time_slot_index + offset
                            if slot < len(time_slots):
                                if grid[(gene.day_index, slot)] is not None:
                                    slots_free = False
                                    break
                        
                        if slots_free:
                            for offset in range(gene.duration_slots):
                                slot = gene.time_slot_index + offset
                                if slot < len(time_slots):
                                    grid[(gene.day_index, slot)] = {
                                        'subject': gene.subject_code,
                                        'instructor': gene.instructor,
                                        'room': room_display,
                                        'start_slot': gene.time_slot_index,
                                        'duration': gene.duration_slots,
                                    }
                    
                    # Add lunch breaks to grid
                    for day in range(len(days)):
                        for slot in full_lunch_slots:
                            if slot < len(time_slots):
                                if grid[(day, slot)] is None:
                                    if day == 0:
                                        grid[(day, slot)] = {
                                            'subject': 'Lunch Break',
                                            'room': lunch_info['label'],
                                            'start_slot': slot,
                                            'duration': 1,
                                            'is_lunch': True
                                        }
                                    else:
                                        grid[(day, slot)] = {
                                            'subject': 'Lunch Break',
                                            'room': '',
                                            'start_slot': slot,
                                            'duration': 1,
                                            'is_lunch': True
                                        }
                    
                    data = []
                    for slot_idx, time in enumerate(time_slots):
                        row = {'Time': time}
                        for day_idx, day in enumerate(days):
                            cell = grid.get((day_idx, slot_idx))
                            if cell:
                                if slot_idx == cell['start_slot']:
                                    if cell.get('is_lunch'):
                                        text = f"Lunch Break\n{cell['room']}" if cell['room'] else "Lunch Break"
                                    else:
                                        text = f"{cell['subject']}\n{cell['instructor']}\n{cell['room']}"
                                    row[day] = text
                                else:
                                    row[day] = ''
                            else:
                                row[day] = ''
                        data.append(row)
                    
                    df = pd.DataFrame(data)
                    
                    section_base_dir = os.path.join(
                        ExportManager.EXPORT_DIR,
                        ExportManager.PROGRAM_SCHEDULE_ROOT,
                        program_name,
                        year_level
                    )
                    os.makedirs(section_base_dir, exist_ok=True)
                    
                    safe_section = section.replace(' ', '_').replace('/', '_')
                    filename = ExportManager.get_timestamp_filename(f"section_{safe_section}")
                    filepath = os.path.join(section_base_dir, filename)
                    
                    with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
                        df.to_excel(writer, sheet_name=f'Section {section}', index=False)
                    
                    workbook = openpyxl.load_workbook(filepath)
                    ws = workbook[f'Section {section}']
                    
                    # Apply styling first (headers, borders, alternating rows, lunch colors)
                    ExportManager.apply_excel_styling(workbook, f'Section {section}', lunch_option=lunch_option)
                    
                    # Then merge blocks and apply subject colors
                    ExportManager._merge_blocks(ws, grid, days, time_slots, subject_colors, column_offset=2)
                    
                    workbook.save(filepath)
                    exported_files.append(filepath)
                    logger.info(f"Exported section schedule: {filepath}")
        
        return exported_files
    
    # ============ EXPORT CONFLICT REPORT ============
    @staticmethod
    def export_conflict_report(chromosome, assignments: List[Dict], config: Dict) -> Optional[str]:
        if not pd or not openpyxl:
            logger.warning("pandas/openpyxl not available; cannot export conflict report.")
            return None
        ExportManager.ensure_export_dir()
        
        if not hasattr(chromosome, 'conflict_details'):
            chromosome.conflict_details = []
        
        conflict_details = chromosome.conflict_details
        rows = []
        days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
        
        if hasattr(chromosome, 'constraint_violations'):
            for vtype, count in chromosome.constraint_violations.items():
                if count > 0:
                    rows.append({
                        'Program': 'N/A',
                        'Year Level': 'N/A',
                        'Instructor': 'N/A',
                        'Section': 'N/A',
                        'Subject Code': 'N/A',
                        'Duration Hours': 'N/A',
                        'Room Type': 'N/A',
                        'Day': 'N/A',
                        'Time Slot': 'N/A',
                        'Conflict Type': 'constraint_violation',
                        'Reason': vtype,
                        'Description': f"{vtype}: {count} violation(s)"
                    })
        
        for conf in conflict_details:
            gene = conf.get('gene')
            
            if gene is None:
                section = conf.get('section', 'N/A')
                subject = conf.get('subject', 'N/A')
                instructor = conf.get('instructor', 'N/A')
                reason = conf.get('reason', 'Unknown')
                detailed_reason = conf.get('detailed_reason', reason)
                msg = conf.get('msg', '')
                program_name = conf.get('program_name', 'N/A')
                year_level = conf.get('year_level', 'N/A')
                
                # Use detailed reason if available
                display_reason = detailed_reason if detailed_reason else reason
                
                # Map common reasons to readable descriptions
                reason_map = {
                    'max_subjects_per_day': 'Instructor already has 4 subjects on this day',
                    'max_hours_per_day': 'Instructor would exceed 12 hours on this day',
                    'lunch_conflict': 'Subject overlaps with lunch break',
                    'instructor_double_booking': 'Instructor double booked at this time',
                    'room_double_booking': 'Room double booked at this time',
                    'room_type_mismatch': 'No suitable room type available',
                    'no_room_available': 'No room available for this subject type',
                    'no_available_slot': 'No available time slot found',
                    'section_overload': 'Section already has 5 subjects on this day',
                    'section_day_full': 'Section already has 5 subjects on this day',
                    'room_full': 'All rooms of this type are full at this time',
                    'no_available_instructor': 'No eligible instructor available for this subject',
                    'unknown': 'Unknown reason',
                    'no_instructor_available': 'No instructor can teach this subject',
                    'instructors_subject_overload': 'All eligible instructors have 4 subjects on all days',
                    'instructors_hours_overload': 'All eligible instructors have 12+ hours on all days',
                    'no_available_slot_combination': 'No combination of instructor, section, room, and time available',
                    'instructor_overload': 'Instructor overloaded (subjects or hours)',
                    'section_overload (max 5 subjects/day)': 'Section has 5 subjects on all days',
                    'section_overload': 'Section has 5 subjects on all days',
                    'lunch_conflict (no slot outside lunch period)': 'All possible times conflict with lunch break',
                }
                
                # Build description
                if display_reason in reason_map:
                    description = reason_map[display_reason]
                else:
                    description = msg if msg else display_reason
                
                rows.append({
                    'Program': program_name,
                    'Year Level': year_level,
                    'Instructor': instructor,
                    'Section': section,
                    'Subject Code': subject,
                    'Duration Hours': conf.get('duration_hours', 'N/A'),
                    'Room Type': conf.get('room_type', 'N/A'),
                    'Day': 'N/A (Unscheduled)',
                    'Time Slot': 'N/A (Unscheduled)',
                    'Conflict Type': 'UNSCHEDULED',
                    'Reason': display_reason,
                    'Description': description
                })
                continue
            
            instructor = gene.instructor
            section = gene.section
            subject_code = gene.subject_code
            duration_hours = gene.duration_hours
            room_type = getattr(gene, 'room_type', 'Lecture')
            day = days[gene.day_index] if 0 <= gene.day_index < len(days) else f"Day {gene.day_index}"
            time_slot = ExportManager.time_slot_to_time(gene.time_slot_index)
            
            conflict_type = conf.get('type', 'Unknown')
            
            reason_map = {
                'instructor_double_booking': 'Instructor double booked',
                'room_double_booking': 'Room double booked',
                'room_type_mismatch': 'Room type does not match requirement',
                'lunch_break_violation': 'Subject overlaps with lunch break',
                'duration_overflow': 'Subject exceeds available time slots',
                'preferred_days_violated': 'Day not in preferred days',
                'instructor_overload': 'Instructor exceeds 12 hours/day',
                'instructor_subject_overload': 'Instructor has >4 subjects/day',
                'section_day_overload': 'Section has too many subjects on this day',
                'overlap': 'Overlap with another subject in same section',
                'unscheduled': 'Subject could not be scheduled (see Reason column)',
                'instructor_not_eligible': 'Instructor is not eligible for this subject',
            }
            
            reason = reason_map.get(conflict_type, conflict_type)
            description = conf.get('msg', reason)
            
            rows.append({
                'Program': gene.program_name if gene.program_name else 'N/A',
                'Year Level': gene.year_level if gene.year_level else 'N/A',
                'Instructor': instructor,
                'Section': section,
                'Subject Code': subject_code,
                'Duration Hours': duration_hours,
                'Room Type': room_type,
                'Day': day,
                'Time Slot': time_slot,
                'Conflict Type': conflict_type,
                'Reason': reason,
                'Description': description
            })
        
        scheduled_subjects = set()
        for gene in chromosome.genes:
            scheduled_subjects.add((gene.section, gene.subject_code))
        
        for assignment in assignments:
            key = (assignment['section'], assignment['subject_code'])
            if key not in scheduled_subjects:
                already_reported = False
                for conf in conflict_details:
                    if conf.get('section') == assignment['section'] and \
                       conf.get('subject') == assignment['subject_code']:
                        already_reported = True
                        break
                if not already_reported:
                    rows.append({
                        'Program': assignment.get('program_name', 'N/A'),
                        'Year Level': assignment.get('year_level', 'N/A'),
                        'Instructor': 'N/A',
                        'Section': assignment['section'],
                        'Subject Code': assignment['subject_code'],
                        'Duration Hours': assignment.get('duration_hours', 'N/A'),
                        'Room Type': assignment.get('room_type', 'N/A'),
                        'Day': 'N/A (Unscheduled)',
                        'Time Slot': 'N/A (Unscheduled)',
                        'Conflict Type': 'UNSCHEDULED',
                        'Reason': 'MISSING',
                        'Description': f"Subject {assignment['subject_code']} in {assignment['section']} was not scheduled"
                    })
        
        if not rows:
            rows.append({
                'Program': 'N/A',
                'Year Level': 'N/A',
                'Instructor': 'N/A',
                'Section': 'N/A',
                'Subject Code': 'N/A',
                'Duration Hours': 'N/A',
                'Room Type': 'N/A',
                'Day': 'N/A',
                'Time Slot': 'N/A',
                'Conflict Type': 'NONE',
                'Reason': 'No conflicts found',
                'Description': 'All subjects were scheduled successfully!'
            })
        
        df = pd.DataFrame(rows)
        filename = ExportManager.get_timestamp_filename("conflict_report")
        filepath = os.path.join(ExportManager.EXPORT_DIR, ExportManager.CONFLICT_REPORT_DIR, filename)
        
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
        
        unscheduled_fill = PatternFill(start_color=ExportManager.COLORS['overlap_bg'], 
                                       end_color=ExportManager.COLORS['overlap_bg'], 
                                       fill_type="solid")
        conflict_fill = PatternFill(start_color=ExportManager.COLORS['conflict_bg'], 
                                    end_color=ExportManager.COLORS['conflict_bg'], 
                                    fill_type="solid")
        
        for row_idx, row in enumerate(ws.iter_rows(min_row=2), start=2):
            conflict_type_cell = ws.cell(row=row_idx, column=10)
            if conflict_type_cell.value in ['UNSCHEDULED', 'MISSING']:
                for cell in row:
                    cell.fill = unscheduled_fill
            elif conflict_type_cell.value == 'constraint_violation':
                for cell in row:
                    cell.fill = conflict_fill
            elif conflict_type_cell.value == 'NONE':
                success_fill = PatternFill(start_color='CCFFCC', end_color='CCFFCC', fill_type="solid")
                for cell in row:
                    cell.fill = success_fill
        
        workbook.save(filepath)
        logger.info(f"Exported conflict report: {filepath} (Total conflicts: {len(rows)})")
        return filepath
    
    # ============ EXPORT ALL SCHEDULES ============
    @staticmethod
    def export_all_schedules(chromosome, assignments: List[Dict], config: Dict) -> Dict[str, any]:
        logger.info("=" * 60)
        logger.info("EXPORTING ALL SCHEDULES AND CONFLICT REPORT")
        logger.info("=" * 60)
        ExportManager.ensure_export_dir()
        
        if not hasattr(chromosome, 'conflict_details'):
            chromosome.conflict_details = []
        
        results = {
            'room_schedules': [],
            'instructor_schedules': [],
            'section_schedules': [],
            'conflict_report': None,
            'export_timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }
        logger.info("\n⚠️ Exporting Conflict Report...")
        results['conflict_report'] = ExportManager.export_conflict_report(chromosome, assignments, config)
        logger.info("\n🏛️ Exporting Room Schedules...")
        results['room_schedules'] = ExportManager.export_room_schedules(chromosome, config)
        logger.info("\n👨‍🏫 Exporting Instructor Schedules...")
        results['instructor_schedules'] = ExportManager.export_instructor_schedules(chromosome, config)
        logger.info("\n📚 Exporting Section Schedules (WITH STAGGERED LUNCH)...")
        results['section_schedules'] = ExportManager.export_section_schedules(chromosome, config)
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
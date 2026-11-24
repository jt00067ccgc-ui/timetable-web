"""
Configuration for Academic Timetable Optimizer
REMOVED: lunch_break_violation from penalty_weights (now a hard constraint)
ADDED: section_double_booking penalty
"""

BASE_CONFIG = {
    'start_hour': 7,
    'end_hour': 20,
    'time_slot_duration': 30,
    'num_time_slots': 26,
    'max_hours_per_day': 8,
    'min_hours_per_day': 3,
    'max_load_per_day': 4,
    'lunch_buffer_slots': 1,
    'lunch_options': [
        {'start': 9, 'end': 11, 'label': '11:30 AM - 12:30 PM'},
        {'start': 8, 'end': 10, 'label': '11:00 AM - 12:00 NN'},
        {'start': 10, 'end': 12, 'label': '12:00 NN - 1:00 PM'},
        {'start': 11, 'end': 13, 'label': '12:30 PM - 1:30 PM'},
    ],
    'penalty_weights': {
        'instructor_double_booking': 10000,
        'room_double_booking': 50000,
        'room_type_mismatch': 500,
        'instructor_overload': 5000,
        'duration_overflow': 800,
        'preferred_days_violated': 5,
        'workload_imbalance': 5,
        'room_insufficient': 100000,
        'section_double_booking': 10000,   # NEW hard constraint
    }
}

def get_config(num_assignments: int) -> dict:
    config = BASE_CONFIG.copy()
    config.update({
        'population_size': 100,
        'generations': 300,
        'crossover_rate': 0.85,
        'mutation_rate': 0.20,
        'elite_percent': 15,
        'stagnation_limit': 50,
        'num_lecture_rooms': 14,
        'num_comlab_rooms': 3,
    })
    return config
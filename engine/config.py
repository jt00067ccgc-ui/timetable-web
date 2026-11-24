"""
Configuration file for the Academic Timetable GA system.
FIXED GA SETTINGS used uniformly across all datasets/test scenarios.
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
        'lunch_break_violation': 800,
        'duration_overflow': 800,
        'preferred_days_violated': 5,
        'workload_imbalance': 5,
        'section_day_hours_violation': 0,
        'section_day_overload': 0,
        'instructor_not_eligible': 100000,
        'section_overlap': 10000,
    }
}

# Fixed GA parameters, used for every dataset regardless of size.
# Set to the configuration previously assigned to the largest/most complex
# test scenario (660 assignments) so that population diversity and search
# depth are sufficient for the hardest case; using the same configuration
# across all test scenarios removes parameter size as a confounding
# variable in the scalability comparison.
FIXED_GA_PARAMS = {
    'population_size': 300,
    'generations': 700,
    'crossover_rate': 0.88,
    'mutation_rate': 0.22,
    'elite_percent': 10,
    'stagnation_limit': 80,
    'init_mode': 'random',   # constraint-aware random initialization (domain-valid genes, conflicts left to the GA)
    'repair_rate': 1.0,      # probability that an offspring goes through conflict repair
}

def get_config(num_assignments: int) -> dict:
    config = BASE_CONFIG.copy()
    config.update(FIXED_GA_PARAMS)
    config.update({
        'description': f'Fixed GA settings (population={FIXED_GA_PARAMS["population_size"]}, '
                        f'generations={FIXED_GA_PARAMS["generations"]}) applied to {num_assignments} assignments',
        'num_assignments': num_assignments,
    })
    return config

DEFAULT_CONFIG = get_config(0)
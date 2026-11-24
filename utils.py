"""
Utility functions for the application.
"""

import logging
from datetime import datetime

def setup_logging(log_file='timetable_ga.log'):
    """Set up logging configuration."""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler()
        ]
    )

def day_index_to_name(index: int) -> str:
    """Convert day index to name."""
    days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    return days[index] if 0 <= index < 6 else 'Unknown'

def time_slot_to_string(slot_index: int, start_hour: int = 7) -> str:
    """Convert time slot index to time string."""
    start_hour_val = start_hour + slot_index
    end_hour_val = start_hour_val + 1
    
    def hour_to_12h(h):
        if h == 0:
            return "12:00am"
        elif h < 12:
            return f"{h}:00am"
        elif h == 12:
            return "12:00pm"
        else:
            return f"{h-12}:00pm"
    
    start_str = hour_to_12h(start_hour_val)
    end_str = hour_to_12h(end_hour_val)
    return f"{start_str} - {end_str}"

def format_duration(seconds: float) -> str:
    """Format duration in seconds to readable string."""
    if seconds < 60:
        return f"{seconds:.1f}s"
    elif seconds < 3600:
        minutes = seconds / 60
        return f"{minutes:.1f}m"
    else:
        hours = seconds / 3600
        return f"{hours:.1f}h"
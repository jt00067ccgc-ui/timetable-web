import os
import tempfile
import unittest

import pandas as pd

from ga_engine import Chromosome, ConstraintValidator, Gene
from io_utils import extract_room_types, normalize_room_type


class RoomTypeTests(unittest.TestCase):
    def test_standard_aliases_and_custom_types(self):
        self.assertEqual(normalize_room_type('Computer Laboratory (ComLab)'), 'ComLab')
        self.assertEqual(normalize_room_type('Science Lab (SciLab)'), 'ScienceLab')
        self.assertEqual(normalize_room_type('Lecture Room'), 'Lecture')
        self.assertEqual(normalize_room_type('Robotics Lab'), 'Robotics Lab')
        self.assertEqual(normalize_room_type('Online'), 'Lecture')

    def test_extracts_room_types_from_valid_schedule_rows(self):
        schedule = pd.DataFrame({
            'Subject Code': ['LEC101', 'COMP101', 'ROB101', 'EMPTY', ''],
            'Duration Hours': ['3', '2', '1', '1', ''],
            'Room Type': ['Lecture Room', 'Computer Laboratory (ComLab)', 'Robotics Lab', None, 'Ignored'],
        })
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, 'schedule.xlsx')
            schedule.to_excel(path, index=False)
            self.assertEqual(
                extract_room_types([path]),
                ['ComLab', 'Lecture', 'Robotics Lab'],
            )

    def test_room_counts_create_separate_custom_inventory(self):
        validator = ConstraintValidator({
            'room_counts': {
                'Lecture': 2,
                'ComLab': 1,
                'ScienceLab': 3,
                'Gym': 2,
                'Robotics Lab': 4,
            },
        }, [])

        self.assertEqual(len(validator.rooms_by_type['Lecture']), 2)
        self.assertEqual(len(validator.rooms_by_type['Robotics Lab']), 4)
        room = validator.rooms_by_type['Robotics Lab'][0]
        gene = Gene(
            instructor='Instructor',
            section='Section',
            subject_code='ROB101',
            day_index=0,
            time_slot_index=0,
            room_id=room,
            duration_slots=2,
            room_type='Robotics Lab',
            duration_hours=1,
        )
        chromosome = Chromosome(genes=[gene])
        validator.calculate_fitness(chromosome)
        self.assertEqual(chromosome.constraint_violations['room_type_mismatch'], 0)

        gene.room_id = 'L1'
        validator.calculate_fitness(chromosome)
        self.assertEqual(chromosome.constraint_violations['room_type_mismatch'], 1)


if __name__ == '__main__':
    unittest.main()

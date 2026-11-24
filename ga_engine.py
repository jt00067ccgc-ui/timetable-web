"""
Genetic Algorithm Engine - WITH ROOM-FILLING LOGIC
FIXED: Duration hours correctly converted to slots
FIXED: Room double booking - fills rooms in order (L1 first, then L2, etc.)
FIXED: Instructor max 8 hours per day
FIXED: STAGGERED LUNCH BREAKS per section - HARD CONSTRAINT (no classes during lunch)
FIXED: Subjects CANNOT be split by lunch - entire block kept together
FIXED: Room limits: RESPECTS USER CONFIGURATION (num_lecture_rooms, num_comlab_rooms)
REMOVED: Section Day Hours Violation and Section Day Overload
REMOVED: Lunch break violations (now a hard constraint - no classes during lunch)
ADDED: Dynamic random seed - each run produces different results
ADDED: Section double booking hard constraint (section cannot have overlapping classes)
ADDED: Fresh random seed at every evolution to guarantee unique regenerations
ADDED: Enhanced day shuffling in initialization, crossover, mutation, and repair
"""

import numpy as np
import random
import time
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass, field
from copy import deepcopy
import logging
import time as time_module
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@dataclass
class Gene:
    instructor: str
    section: str
    subject_code: str
    day_index: int
    time_slot_index: int
    room_id: str
    duration_slots: int
    preferred_days: List[int] = field(default_factory=list)
    requires_comlab: bool = False
    lunch_option: int = 0
    duration_hours: float = 0.0

@dataclass
class Chromosome:
    genes: List[Gene] = field(default_factory=list)
    fitness: float = 0.0
    constraint_violations: Dict[str, int] = field(default_factory=dict)
    conflict_details: List[Dict] = field(default_factory=list)

class ConstraintValidator:
    def __init__(self, config: Dict):
        self.config = config
        self.num_days = 6
        self.num_slots = config.get('num_time_slots', 26)
        self.max_load_per_day = config.get('max_load_per_day', 4)
        self.max_hours_per_day = config.get('max_hours_per_day', 8)
        self.min_hours_per_day = config.get('min_hours_per_day', 3)
        self.max_hours_per_instructor_per_day = 8
        self.lunch_buffer_slots = config.get('lunch_buffer_slots', 1)
        self.lunch_options = config.get('lunch_options', [
            {'start': 9, 'end': 11, 'label': '11:30 AM - 12:30 PM'},
            {'start': 8, 'end': 10, 'label': '11:00 AM - 12:00 NN'},
            {'start': 10, 'end': 12, 'label': '12:00 NN - 1:00 PM'},
            {'start': 11, 'end': 13, 'label': '12:30 PM - 1:30 PM'},
        ])
        self.penalty_weights = config.get('penalty_weights', {
            'instructor_double_booking': 10000,
            'room_double_booking': 50000,
            'room_type_mismatch': 500,
            'instructor_overload': 5000,
            'duration_overflow': 800,
            'preferred_days_violated': 5,
            'workload_imbalance': 5,
            'room_insufficient': 100000,
            'section_double_booking': 10000,
        })
        self._fitness_cache = {}
        self._cache_hits = 0
        self._cache_misses = 0

        self.num_lecture_rooms = config.get('num_lecture_rooms', 14)
        self.num_comlab_rooms = config.get('num_comlab_rooms', 3)

        if self.num_lecture_rooms < 1:
            self.num_lecture_rooms = 1
        if self.num_comlab_rooms < 1:
            self.num_comlab_rooms = 1

        logger.info(f"Room configuration: {self.num_lecture_rooms} lecture rooms, {self.num_comlab_rooms} ComLab rooms")
        self.rooms = self._init_rooms()
        self._total_room_capacity = self._calculate_total_capacity()

        self._lunch_slot_cache = {}
        for opt in range(len(self.lunch_options)):
            self._lunch_slot_cache[opt] = self._get_lunch_slots_raw(opt)

    def _init_rooms(self) -> Dict[str, str]:
        rooms = {}
        for i in range(1, self.num_lecture_rooms + 1):
            rooms[f'L{i}'] = 'Lecture'
        for i in range(1, self.num_comlab_rooms + 1):
            rooms[f'C{i}'] = 'ComLab'
        rooms['Online'] = 'Online'
        rooms['Gym'] = 'Gym'
        logger.info(f"Available rooms: {', '.join(rooms.keys())}")
        return rooms

    def _calculate_total_capacity(self) -> int:
        lecture_count = self.num_lecture_rooms
        comlab_count = self.num_comlab_rooms
        total_rooms = lecture_count + comlab_count
        return total_rooms * self.num_slots * self.num_days

    def _get_lunch_slots_raw(self, lunch_option: int) -> List[int]:
        if 0 <= lunch_option < len(self.lunch_options):
            option = self.lunch_options[lunch_option]
            return list(range(option['start'], option['end']))
        return list(range(9, 11))

    def get_lunch_slots_with_buffer(self, lunch_option: int) -> List[int]:
        if 0 <= lunch_option < len(self.lunch_options):
            option = self.lunch_options[lunch_option]
            lunch_slots = list(range(option['start'], option['end']))
            buffer_end = option['end'] + self.lunch_buffer_slots
            buffer_slots = list(range(option['end'], min(buffer_end, self.num_slots)))
            return lunch_slots + buffer_slots
        return list(range(9, 11))

    def get_lunch_slots(self, lunch_option: int) -> List[int]:
        return self._lunch_slot_cache.get(lunch_option, list(range(9, 11)))

    def get_lunch_label(self, lunch_option: int) -> str:
        if 0 <= lunch_option < len(self.lunch_options):
            return self.lunch_options[lunch_option]['label']
        return '11:30 AM - 12:30 PM'

    def is_slot_range_valid(self, start_slot: int, duration_slots: int, lunch_option: int = 0) -> bool:
        end_slot = start_slot + duration_slots
        if end_slot > self.num_slots:
            return False
        lunch_slots = self.get_lunch_slots(lunch_option)
        for slot in range(start_slot, end_slot):
            if slot in lunch_slots:
                return False
        return True

    def find_valid_slot(self, gene: Gene, used_instructors: Dict, used_rooms: Dict,
                        comlab_rooms: List[str], lecture_rooms: List[str],
                        used_sections: Dict = None) -> Tuple[int, int, str, bool]:
        duration_slots = gene.duration_slots
        lunch_option = gene.lunch_option
        instructor = gene.instructor
        is_special = gene.room_id in ['Online', 'Gym']

        if is_special:
            eligible_rooms = [gene.room_id]
        elif gene.requires_comlab:
            eligible_rooms = comlab_rooms
        else:
            eligible_rooms = lecture_rooms

        if not eligible_rooms:
            return gene.day_index, gene.time_slot_index, gene.room_id, False

        # Try preferred days first, then all days
        days_to_try = []
        if gene.preferred_days:
            days_to_try = gene.preferred_days + [d for d in range(6) if d not in gene.preferred_days]
        else:
            days_to_try = list(range(6))
        # Shuffle to add randomness
        random.shuffle(days_to_try)

        for day in days_to_try:
            if day >= 6:
                continue
            # Try random order of slots to increase diversity
            slots = list(range(self.num_slots - duration_slots + 1))
            random.shuffle(slots)
            for slot in slots:
                if not self.is_slot_range_valid(slot, duration_slots, lunch_option):
                    continue
                # Check section availability
                if used_sections is not None:
                    sec_key = (gene.section, day, slot)
                    if sec_key in used_sections:
                        continue
                    section_ok = True
                    for offset in range(duration_slots):
                        if (gene.section, day, slot + offset) in used_sections:
                            section_ok = False
                            break
                    if not section_ok:
                        continue
                if not self.check_instructor_availability(instructor, day, slot, duration_slots, used_instructors):
                    continue
                for room in eligible_rooms:
                    if self.check_room_availability(room, day, slot, duration_slots, used_rooms):
                        return day, slot, room, True

        # Fallback: no valid slot found
        return gene.day_index, gene.time_slot_index, gene.room_id, False

    def hours_to_slots(self, hours) -> int:
        try:
            hours = float(hours)
        except (ValueError, TypeError):
            hours = 1.0
        return int(hours * 2)

    def check_room_availability(self, room: str, day: int, start_slot: int, duration_slots: int,
                                used_rooms: Dict) -> bool:
        for offset in range(duration_slots):
            slot = start_slot + offset
            if slot >= self.num_slots:
                return False
            if (room, day, slot) in used_rooms:
                return False
        return True

    def reserve_room_slots(self, room: str, day: int, start_slot: int, duration_slots: int,
                           used_rooms: Dict) -> None:
        for offset in range(duration_slots):
            slot = start_slot + offset
            used_rooms[(room, day, slot)] = True

    def check_instructor_availability(self, instructor: str, day: int, start_slot: int, duration_slots: int,
                                      used_instructors: Dict) -> bool:
        for offset in range(duration_slots):
            slot = start_slot + offset
            if slot >= self.num_slots:
                return False
            if (instructor, day, slot) in used_instructors:
                return False
        return True

    def reserve_instructor_slots(self, instructor: str, day: int, start_slot: int, duration_slots: int,
                                 used_instructors: Dict) -> None:
        for offset in range(duration_slots):
            slot = start_slot + offset
            used_instructors[(instructor, day, slot)] = True

    def calculate_fitness(self, chromosome: Chromosome) -> float:
        violations = {
            'instructor_double_booking': 0,
            'room_double_booking': 0,
            'room_type_mismatch': 0,
            'instructor_overload': 0,
            'duration_overflow': 0,
            'preferred_days_violated': 0,
            'workload_imbalance': 0,
            'room_insufficient': 0,
            'section_double_booking': 0,
        }
        conflict_details = []

        instructor_slots = {}
        room_slots = {}
        section_slots = {}
        daily_load = {}
        instructor_daily_hours = {}

        valid_rooms = set(self.rooms.keys())
        valid_special_rooms = {'Online', 'Gym'}

        for gene in chromosome.genes:
            end_slot = gene.time_slot_index + gene.duration_slots
            if end_slot > self.num_slots:
                violations['duration_overflow'] += 1
                conflict_details.append({
                    'type': 'duration_overflow',
                    'gene': gene,
                    'section': gene.section,
                    'subject': gene.subject_code,
                    'msg': f"Duration exceeds available slots ({end_slot} > {self.num_slots})"
                })

            if gene.room_id not in valid_rooms and gene.room_id not in valid_special_rooms:
                violations['room_insufficient'] += 1
                conflict_details.append({
                    'type': 'room_insufficient',
                    'gene': gene,
                    'section': gene.section,
                    'subject': gene.subject_code,
                    'msg': f"Room {gene.room_id} does not exist. Only {len(valid_rooms)} rooms available."
                })
                continue

            if gene.room_id not in valid_special_rooms:
                room_type = self.rooms.get(gene.room_id, 'Lecture')
                if gene.requires_comlab and room_type != 'ComLab':
                    violations['room_type_mismatch'] += 1
                    conflict_details.append({
                        'type': 'room_type_mismatch',
                        'gene': gene,
                        'section': gene.section,
                        'subject': gene.subject_code,
                        'msg': f"Room {gene.room_id} is {room_type}, needs ComLab"
                    })

            if gene.preferred_days and gene.day_index not in gene.preferred_days:
                violations['preferred_days_violated'] += 1
                conflict_details.append({
                    'type': 'preferred_days_violated',
                    'gene': gene,
                    'section': gene.section,
                    'subject': gene.subject_code,
                    'msg': f"Day {gene.day_index} not in preferred {gene.preferred_days}"
                })

            inst_key = (gene.instructor, gene.day_index)
            instructor_daily_hours[inst_key] = instructor_daily_hours.get(inst_key, 0) + gene.duration_hours

            for slot in range(gene.time_slot_index, end_slot):
                inst_slot_key = (gene.instructor, gene.day_index, slot)
                if inst_slot_key in instructor_slots:
                    violations['instructor_double_booking'] += 1
                    conflict_details.append({
                        'type': 'instructor_double_booking',
                        'gene': gene,
                        'section': gene.section,
                        'subject': gene.subject_code,
                        'msg': f"Instructor {gene.instructor} double booked at day {gene.day_index}, slot {slot}"
                    })
                else:
                    instructor_slots[inst_slot_key] = True

                if gene.room_id not in valid_special_rooms:
                    room_key = (gene.room_id, gene.day_index, slot)
                    if room_key in room_slots:
                        violations['room_double_booking'] += 1
                        conflict_details.append({
                            'type': 'room_double_booking',
                            'gene': gene,
                            'section': gene.section,
                            'subject': gene.subject_code,
                            'msg': f"Room {gene.room_id} double booked at day {gene.day_index}, slot {slot}"
                        })
                    else:
                        room_slots[room_key] = True

                # SECTION DOUBLE BOOKING
                sec_key = (gene.section, gene.day_index, slot)
                if sec_key in section_slots:
                    violations['section_double_booking'] += 1
                    conflict_details.append({
                        'type': 'section_double_booking',
                        'gene': gene,
                        'section': gene.section,
                        'subject': gene.subject_code,
                        'msg': f"Section {gene.section} double booked at day {gene.day_index}, slot {slot}"
                    })
                else:
                    section_slots[sec_key] = True

            load_key = (gene.instructor, gene.day_index)
            daily_load[load_key] = daily_load.get(load_key, 0) + 1

        for (instructor, day), hours in instructor_daily_hours.items():
            if hours > self.max_hours_per_instructor_per_day:
                violations['instructor_overload'] += 1
                conflict_details.append({
                    'type': 'instructor_overload',
                    'gene': None,
                    'msg': f"Instructor {instructor} on day {day} has {hours}h > {self.max_hours_per_instructor_per_day}"
                })

        for load in daily_load.values():
            if load > self.max_load_per_day:
                violations['instructor_overload'] += (load - self.max_load_per_day)

        total = 0
        for vtype, count in violations.items():
            if count > 0:
                total += self.penalty_weights.get(vtype, 100) * count

        chromosome.constraint_violations = violations
        chromosome.conflict_details = conflict_details
        chromosome.fitness = total
        return total

    def is_perfect(self, chromosome: Chromosome) -> bool:
        return chromosome.fitness == 0.0

class GeneticAlgorithm:
    def __init__(self, assignments: List[Dict], config: Dict, progress_callback=None):
        self.assignments = assignments
        self.config = config
        self.progress_callback = progress_callback or self._default_callback

        self.population_size = config.get('population_size', 100)
        self.max_generations = config.get('generations', 300)
        self.crossover_rate = config.get('crossover_rate', 0.85)
        self.mutation_rate = config.get('mutation_rate', 0.20)
        self.elite_count = max(5, int(self.population_size * config.get('elite_percent', 15) / 100))
        self.max_load_per_day = config.get('max_load_per_day', 4)
        self.stagnation_limit = config.get('stagnation_limit', 50)

        self.validator = ConstraintValidator(config)

        self.best_fitness_history = []
        self.avg_fitness_history = []
        self.convergence_generation = None
        self.execution_time = 0
        self.generations_run = 0
        self.early_stopped = False

        num_assignments = len(assignments)
        self.tournament_size = max(3, min(7, num_assignments // 10))
        self.best_ever_fitness = float('inf')
        self.stagnation_counter = 0
        self.room_usage = {}

        logger.info("=" * 60)
        logger.info("GA SETTINGS")
        logger.info("=" * 60)
        logger.info(f"   Population Size:   {self.population_size}")
        logger.info(f"   Generations:       {self.max_generations}")
        logger.info(f"   Crossover Rate:    {self.crossover_rate}")
        logger.info(f"   Mutation Rate:     {self.mutation_rate}")
        logger.info(f"   Elite Percent:     {config.get('elite_percent', 15)}%")
        logger.info(f"   Stagnation Limit:  {self.stagnation_limit}")
        logger.info(f"   Total Assignments: {num_assignments}")
        logger.info(f"   Lecture Rooms:     {self.validator.num_lecture_rooms}")
        logger.info(f"   ComLab Rooms:      {self.validator.num_comlab_rooms}")
        logger.info("=" * 60)

        total_capacity = self.validator._total_room_capacity
        if num_assignments > total_capacity:
            logger.warning(f"⚠️ Total assignments ({num_assignments}) exceed total room capacity ({total_capacity})")
            logger.warning("This may result in unscheduled subjects.")

    def _default_callback(self, gen, fitness, message, ga_type="[GA]"):
        logger.info(f"{ga_type} Gen {gen}: Fitness={fitness:.2f} - {message}")

    def _get_rooms_in_fill_order(self, is_comlab: bool) -> List[str]:
        if is_comlab:
            return [f'C{i}' for i in range(1, self.validator.num_comlab_rooms + 1)]
        else:
            return [f'L{i}' for i in range(1, self.validator.num_lecture_rooms + 1)]

    def _assign_room_smart(self, assignment: Dict, day: int, slot: int, duration_slots: int,
                           comlab_rooms: List[str], lecture_rooms: List[str],
                           used_rooms: Dict, room_load: Dict = None) -> Tuple[str, bool]:
        room_type = assignment.get('room_type', 'Lecture')
        is_special = room_type == 'Online' or room_type == 'Gym'
        if is_special:
            return room_type, False

        if assignment.get('requires_comlab') or room_type == 'ComLab':
            requires_comlab = True
            all_rooms = self._get_rooms_in_fill_order(True)
            available_rooms = [r for r in all_rooms if r in comlab_rooms]
            if not available_rooms:
                if lecture_rooms:
                    available_rooms = lecture_rooms
                    requires_comlab = False
                else:
                    return 'C1', requires_comlab
        else:
            requires_comlab = False
            all_rooms = self._get_rooms_in_fill_order(False)
            available_rooms = [r for r in all_rooms if r in lecture_rooms]
            if not available_rooms:
                if comlab_rooms:
                    available_rooms = comlab_rooms
                    requires_comlab = True
                else:
                    return 'L1', requires_comlab

        for room in available_rooms:
            is_available = True
            for offset in range(duration_slots):
                check_slot = slot + offset
                if check_slot >= self.validator.num_slots:
                    is_available = False
                    break
                room_key = (room, day, check_slot)
                if room_key in used_rooms:
                    is_available = False
                    break
            if is_available:
                for offset in range(duration_slots):
                    check_slot = slot + offset
                    used_rooms[(room, day, check_slot)] = True
                if room_load is not None:
                    room_load[room] = room_load.get(room, 0) + 1
                self.room_usage[room] = self.room_usage.get(room, 0) + 1
                return room, requires_comlab

        if room_load is not None and available_rooms:
            available_rooms_sorted = sorted(available_rooms, key=lambda r: (room_load.get(r, 0), int(r[1:])))
            for room in available_rooms_sorted:
                for offset in range(duration_slots):
                    check_slot = slot + offset
                    if check_slot >= self.validator.num_slots:
                        break
                    room_key = (room, day, check_slot)
                    if room_key in used_rooms:
                        break
                else:
                    for offset in range(duration_slots):
                        check_slot = slot + offset
                        used_rooms[(room, day, check_slot)] = True
                    room_load[room] = room_load.get(room, 0) + 1
                    self.room_usage[room] = self.room_usage.get(room, 0) + 1
                    return room, requires_comlab

        return available_rooms[0] if available_rooms else ('C1' if requires_comlab else 'L1'), requires_comlab

    def _hours_to_slots(self, hours) -> int:
        try:
            hours = float(hours)
        except (ValueError, TypeError):
            hours = 1.0
        return int(hours * 2)

    def _get_best_lunch_for_section(self, genes: List[Gene], used_instructors: Dict, used_rooms: Dict,
                                    comlab_rooms: List[str], lecture_rooms: List[str],
                                    used_sections: Dict = None) -> int:
        if not genes:
            return 0

        num_lunch = len(self.validator.lunch_options)
        best_lunch = 0
        best_score = -1

        for lunch_option in range(num_lunch):
            score = 0
            for gene in genes:
                if self.validator.is_slot_range_valid(gene.time_slot_index, gene.duration_slots, lunch_option):
                    if self.validator.check_instructor_availability(
                        gene.instructor, gene.day_index, gene.time_slot_index, gene.duration_slots, used_instructors
                    ):
                        score += 1
                    if gene.room_id not in ['Online', 'Gym']:
                        if self.validator.check_room_availability(
                            gene.room_id, gene.day_index, gene.time_slot_index, gene.duration_slots, used_rooms
                        ):
                            score += 1
                    if used_sections is not None:
                        sec_ok = True
                        for offset in range(gene.duration_slots):
                            if (gene.section, gene.day_index, gene.time_slot_index + offset) in used_sections:
                                sec_ok = False
                                break
                        if sec_ok:
                            score += 1
            if score > best_score:
                best_score = score
                best_lunch = lunch_option

        return best_lunch

    def _repair_chromosome(self, chromosome: Chromosome) -> Chromosome:
        repaired = deepcopy(chromosome)

        rooms = list(self.validator.rooms.keys())
        comlab_rooms = [r for r in rooms if self.validator.rooms[r] == 'ComLab']
        lecture_rooms = [r for r in rooms if self.validator.rooms[r] == 'Lecture']

        used_instructors = {}
        used_rooms = {}
        used_sections = {}

        section_genes = {}
        for gene in repaired.genes:
            if gene.section not in section_genes:
                section_genes[gene.section] = []
            section_genes[gene.section].append(gene)

        for section, genes in section_genes.items():
            if not genes:
                continue
            best_lunch = self._get_best_lunch_for_section(genes, used_instructors, used_rooms,
                                                          comlab_rooms, lecture_rooms, used_sections)
            for gene in genes:
                gene.lunch_option = best_lunch

        genes_sorted = sorted(repaired.genes, key=lambda g: g.duration_slots, reverse=True)

        for gene in genes_sorted:
            is_special = gene.room_id in ['Online', 'Gym']
            if not is_special and gene.room_id not in self.validator.rooms:
                if gene.requires_comlab and comlab_rooms:
                    gene.room_id = comlab_rooms[0]
                elif not gene.requires_comlab and lecture_rooms:
                    gene.room_id = lecture_rooms[0]
                else:
                    continue

            # First, check if current assignment is valid (including section)
            sec_ok = True
            for offset in range(gene.duration_slots):
                if (gene.section, gene.day_index, gene.time_slot_index + offset) in used_sections:
                    sec_ok = False
                    break
            if self.validator.is_slot_range_valid(gene.time_slot_index, gene.duration_slots, gene.lunch_option) and \
               self.validator.check_instructor_availability(
                   gene.instructor, gene.day_index, gene.time_slot_index, gene.duration_slots, used_instructors
               ) and \
               (is_special or self.validator.check_room_availability(
                   gene.room_id, gene.day_index, gene.time_slot_index, gene.duration_slots, used_rooms
               )) and sec_ok:
                # reserve
                self.validator.reserve_instructor_slots(
                    gene.instructor, gene.day_index, gene.time_slot_index, gene.duration_slots, used_instructors
                )
                if not is_special:
                    self.validator.reserve_room_slots(
                        gene.room_id, gene.day_index, gene.time_slot_index, gene.duration_slots, used_rooms
                    )
                for offset in range(gene.duration_slots):
                    used_sections[(gene.section, gene.day_index, gene.time_slot_index + offset)] = True
                continue

            # Need to find a new slot – try to change day as well
            day, slot, room, found = self.validator.find_valid_slot(
                gene, used_instructors, used_rooms, comlab_rooms, lecture_rooms, used_sections
            )

            if found:
                gene.day_index = day
                gene.time_slot_index = slot
                gene.room_id = room
                self.validator.reserve_instructor_slots(
                    gene.instructor, day, slot, gene.duration_slots, used_instructors
                )
                if room not in ['Online', 'Gym']:
                    self.validator.reserve_room_slots(room, day, slot, gene.duration_slots, used_rooms)
                for offset in range(gene.duration_slots):
                    used_sections[(gene.section, day, slot + offset)] = True
            else:
                # If still not found, leave as is; will be penalized
                logger.warning(f"Could not repair gene {gene.subject_code} for section {gene.section}")

        return repaired

    def initialize_population(self) -> List[Chromosome]:
        population = []
        rooms = list(self.validator.rooms.keys())
        comlab_rooms = [r for r in rooms if self.validator.rooms[r] == 'ComLab']
        lecture_rooms = [r for r in rooms if self.validator.rooms[r] == 'Lecture']
        num_lunch = len(self.validator.lunch_options)
        all_days = list(range(6))

        for pop_idx in range(self.population_size):
            genes = []
            used_rooms = {}
            used_instructors = {}
            used_sections = {}
            room_load = {}
            instructor_day_count = {}
            instructor_daily_hours = {}

            section_assignments = {}
            for assignment in self.assignments:
                section = assignment['section']
                if section not in section_assignments:
                    section_assignments[section] = []
                section_assignments[section].append(assignment)

            section_lunch_options = {}
            for section in section_assignments.keys():
                section_lunch_options[section] = random.randint(0, num_lunch - 1)

            for section, assignments_list in section_assignments.items():
                lunch_option = section_lunch_options[section]

                assignments_list = sorted(
                    assignments_list,
                    key=lambda x: (len(x.get('preferred_days', [])), x.get('duration_hours', 1)),
                    reverse=True
                )
                for assignment in assignments_list:
                    duration_hours = assignment.get('duration_hours', 1)
                    try:
                        duration_hours = float(duration_hours)
                    except (ValueError, TypeError):
                        duration_hours = 1.0
                    duration_slots = self._hours_to_slots(duration_hours)
                    pref_days = assignment.get('preferred_days', [])
                    instructor = assignment['instructor']
                    room_type = assignment.get('room_type', 'Lecture')

                    if instructor not in instructor_day_count:
                        instructor_day_count[instructor] = {day: 0 for day in range(6)}

                    # Determine candidate days (preferred first, then others, shuffled)
                    if pref_days:
                        candidate_days = pref_days + [d for d in all_days if d not in pref_days]
                    else:
                        candidate_days = all_days.copy()
                    random.shuffle(candidate_days)

                    assigned = False
                    for day in candidate_days:
                        inst_hours = instructor_daily_hours.get((instructor, day), 0)
                        if inst_hours + duration_hours > 8:
                            continue

                        # Generate valid time slots for this day
                        valid_slots = []
                        for slot in range(self.validator.num_slots - duration_slots + 1):
                            if self.validator.is_slot_range_valid(slot, duration_slots, lunch_option):
                                if self.validator.check_instructor_availability(
                                    instructor, day, slot, duration_slots, used_instructors
                                ):
                                    # Check section availability
                                    sec_ok = True
                                    for offset in range(duration_slots):
                                        if (section, day, slot + offset) in used_sections:
                                            sec_ok = False
                                            break
                                    if sec_ok:
                                        valid_slots.append(slot)
                        if valid_slots:
                            slot = random.choice(valid_slots)
                            room, requires_comlab = self._assign_room_smart(
                                assignment, day, slot, duration_slots,
                                comlab_rooms, lecture_rooms, used_rooms, room_load
                            )
                            self.validator.reserve_instructor_slots(
                                instructor, day, slot, duration_slots, used_instructors
                            )
                            for offset in range(duration_slots):
                                used_sections[(section, day, slot + offset)] = True
                            instructor_day_count[instructor][day] = instructor_day_count[instructor].get(day, 0) + 1
                            instructor_daily_hours[(instructor, day)] = instructor_daily_hours.get((instructor, day), 0) + duration_hours

                            genes.append(Gene(
                                instructor=assignment['instructor'],
                                section=assignment['section'],
                                subject_code=assignment['subject_code'],
                                day_index=day,
                                time_slot_index=slot,
                                room_id=room,
                                duration_slots=duration_slots,
                                preferred_days=pref_days,
                                requires_comlab=requires_comlab,
                                lunch_option=lunch_option,
                                duration_hours=duration_hours
                            ))
                            assigned = True
                            break
                    if not assigned:
                        # Fallback: try any day with any valid slot
                        fallback_days = list(range(6))
                        random.shuffle(fallback_days)
                        for day in fallback_days:
                            valid_slots = []
                            for slot in range(self.validator.num_slots - duration_slots + 1):
                                if self.validator.is_slot_range_valid(slot, duration_slots, lunch_option):
                                    sec_ok = True
                                    for offset in range(duration_slots):
                                        if (section, day, slot + offset) in used_sections:
                                            sec_ok = False
                                            break
                                    if sec_ok:
                                        valid_slots.append(slot)
                            if valid_slots:
                                slot = random.choice(valid_slots)
                                room, requires_comlab = self._assign_room_smart(
                                    assignment, day, slot, duration_slots,
                                    comlab_rooms, lecture_rooms, used_rooms, room_load
                                )
                                genes.append(Gene(
                                    instructor=assignment['instructor'],
                                    section=assignment['section'],
                                    subject_code=assignment['subject_code'],
                                    day_index=day,
                                    time_slot_index=slot,
                                    room_id=room,
                                    duration_slots=duration_slots,
                                    preferred_days=pref_days,
                                    requires_comlab=requires_comlab,
                                    lunch_option=lunch_option,
                                    duration_hours=duration_hours
                                ))
                                assigned = True
                                break
                        if not assigned:
                            # Extreme fallback: just assign to any slot without section check (will be penalized)
                            day = random.choice(all_days)
                            slot = random.randint(0, self.validator.num_slots - duration_slots)
                            room, requires_comlab = self._assign_room_smart(
                                assignment, day, slot, duration_slots,
                                comlab_rooms, lecture_rooms, used_rooms, room_load
                            )
                            genes.append(Gene(
                                instructor=assignment['instructor'],
                                section=assignment['section'],
                                subject_code=assignment['subject_code'],
                                day_index=day,
                                time_slot_index=slot,
                                room_id=room,
                                duration_slots=duration_slots,
                                preferred_days=pref_days,
                                requires_comlab=requires_comlab,
                                lunch_option=lunch_option,
                                duration_hours=duration_hours
                            ))

            chromo = Chromosome(genes=genes)
            chromo = self._repair_chromosome(chromo)
            chromo.fitness = self.validator.calculate_fitness(chromo)
            population.append(chromo)
            if pop_idx % 10 == 0:
                logger.info(f"Population {pop_idx + 1}/{self.population_size} initialized")
        return population

    def evaluate_population(self, population: List[Chromosome]) -> List[Chromosome]:
        for c in population:
            c.fitness = self.validator.calculate_fitness(c)
        return population

    def select_parent(self, population: List[Chromosome]) -> Chromosome:
        tournament = random.sample(population, self.tournament_size)
        return min(tournament, key=lambda x: x.fitness)

    def crossover(self, p1: Chromosome, p2: Chromosome) -> Chromosome:
        if random.random() > self.crossover_rate:
            return deepcopy(p1 if p1.fitness < p2.fitness else p2)

        better = p1 if p1.fitness < p2.fitness else p2
        worse = p2 if p1.fitness < p2.fitness else p1

        child_genes = []
        # Uniform crossover: for each gene, decide which parent contributes
        for i in range(len(p1.genes)):
            if random.random() < 0.65:
                child_genes.append(deepcopy(better.genes[i]))
            else:
                child_genes.append(deepcopy(worse.genes[i]))

        child = Chromosome(genes=child_genes)

        # ─── Enhanced day‑swapping crossover ───
        # With 30% probability, swap the day of two random genes between parents (if preferred days allow)
        if random.random() < 0.3 and len(child.genes) >= 2:
            idx1 = random.randint(0, len(child.genes)-1)
            idx2 = random.randint(0, len(child.genes)-1)
            if idx1 != idx2:
                g1 = child.genes[idx1]
                g2 = child.genes[idx2]
                # Check if swapping days is allowed by preferred days
                if (not g1.preferred_days or g2.day_index in g1.preferred_days) and \
                   (not g2.preferred_days or g1.day_index in g2.preferred_days):
                    # swap days
                    g1.day_index, g2.day_index = g2.day_index, g1.day_index

        # Repair to fix any constraint violations caused by crossover
        child = self._repair_chromosome(child)
        child.fitness = self.validator.calculate_fitness(child)
        return child

    def mutate(self, chromosome: Chromosome, generation: int = 0) -> Chromosome:
        progress = generation / self.max_generations
        if progress > 0.7:
            rate = min(0.3, self.mutation_rate * 1.3)
        else:
            rate = self.mutation_rate

        mutated = deepcopy(chromosome)
        rooms = list(self.validator.rooms.keys())
        comlab_rooms = [r for r in rooms if self.validator.rooms[r] == 'ComLab']
        lecture_rooms = [r for r in rooms if self.validator.rooms[r] == 'Lecture']

        for gene in mutated.genes:
            if random.random() < rate:
                # Increase probability of day mutation to 50%
                mut_type = random.choices(['day', 'time', 'room'], weights=[0.50, 0.30, 0.20])[0]
                if mut_type == 'day':
                    # Choose a day from preferred days if available, else any day
                    if gene.preferred_days:
                        new_day = random.choice(gene.preferred_days)
                    else:
                        new_day = random.randint(0, 5)
                    # Try to keep the same time, but adjust if needed
                    gene.day_index = new_day
                elif mut_type == 'time':
                    lunch_option = gene.lunch_option
                    valid_slots = []
                    for slot in range(self.validator.num_slots - gene.duration_slots + 1):
                        if self.validator.is_slot_range_valid(slot, gene.duration_slots, lunch_option):
                            valid_slots.append(slot)
                    if valid_slots:
                        gene.time_slot_index = random.choice(valid_slots)
                elif mut_type == 'room':
                    if gene.room_id in ['Online', 'Gym']:
                        continue
                    if gene.requires_comlab:
                        if comlab_rooms:
                            gene.room_id = random.choice(comlab_rooms)
                    else:
                        if lecture_rooms:
                            gene.room_id = random.choice(lecture_rooms)

        mutated = self._repair_chromosome(mutated)
        mutated.fitness = self.validator.calculate_fitness(mutated)
        return mutated

    def evolve(self) -> Tuple[Chromosome, List[float], List[float], Dict]:
        # ─── FRESH RANDOM SEED FOR EVERY EVOLUTION ───
        seed_value = int(time.time_ns()) ^ int.from_bytes(os.urandom(4), 'big')
        random.seed(seed_value)
        np.random.seed(seed_value % 2**32)
        logger.info(f"Evolution random seed: {seed_value}")

        start = time_module.time()
        if self.progress_callback:
            self.progress_callback(0, 0, "Initializing population...", "[GA]")
        population = self.initialize_population()
        self.generations_run = 0
        self.early_stopped = False
        self.best_fitness_history = []
        self.avg_fitness_history = []
        self.convergence_generation = None
        self.best_ever_fitness = float('inf')
        self.stagnation_counter = 0

        for gen in range(self.max_generations):
            population = self.evaluate_population(population)
            population.sort(key=lambda x: x.fitness)
            best = population[0]
            if best.fitness < self.best_ever_fitness:
                self.best_ever_fitness = best.fitness
                self.stagnation_counter = 0
            else:
                self.stagnation_counter += 1
            generation_num = gen + 1
            self.generations_run = generation_num
            self.best_fitness_history.append(best.fitness)
            self.avg_fitness_history.append(np.mean([c.fitness for c in population[:20]]))
            if self.stagnation_counter >= self.stagnation_limit:
                if self.convergence_generation is None:
                    self.convergence_generation = generation_num

            hard = sum(v for k, v in best.constraint_violations.items()
                      if k not in ['preferred_days_violated', 'workload_imbalance'])
            soft = sum(v for k, v in best.constraint_violations.items()
                      if k in ['preferred_days_violated', 'workload_imbalance'])

            if self.progress_callback:
                self.progress_callback(generation_num, best.fitness, f"Hard: {hard}, Soft: {soft}", "[GA]")
            if best.fitness == 0:
                self.early_stopped = True
                self.convergence_generation = generation_num
                if self.progress_callback:
                    self.progress_callback(generation_num, 0, "Perfect schedule found! Stopping early.", "[GA]")
                break
            if self.stagnation_counter > self.stagnation_limit * 2:
                if self.progress_callback:
                    self.progress_callback(generation_num, best.fitness, f"No improvement - stopping", "[GA]")
                break
            next_pop = []
            elite_count = self.elite_count
            next_pop.extend(deepcopy(population[:elite_count]))
            while len(next_pop) < self.population_size:
                p1 = self.select_parent(population)
                p2 = self.select_parent(population)
                child = self.crossover(p1, p2)
                # Optional additional day shuffle after crossover (5% chance)
                if random.random() < 0.05 and len(child.genes) >= 2:
                    # swap days of two random genes to create extra diversity
                    i1 = random.randint(0, len(child.genes)-1)
                    i2 = random.randint(0, len(child.genes)-1)
                    if i1 != i2:
                        g1 = child.genes[i1]
                        g2 = child.genes[i2]
                        if (not g1.preferred_days or g2.day_index in g1.preferred_days) and \
                           (not g2.preferred_days or g1.day_index in g2.preferred_days):
                            g1.day_index, g2.day_index = g2.day_index, g1.day_index
                next_pop.append(child)
            population = next_pop

        population = self.evaluate_population(population)
        population.sort(key=lambda x: x.fitness)
        best = population[0]
        self.execution_time = time_module.time() - start
        stats = {
            'execution_time': self.execution_time,
            'convergence_generation': self.convergence_generation,
            'final_fitness': best.fitness,
            'best_fitness_history': self.best_fitness_history,
            'avg_fitness_history': self.avg_fitness_history,
            'generations_run': self.generations_run,
            'early_stopped': self.early_stopped,
            'population_size': self.population_size,
            'max_generations': self.max_generations,
            'num_assignments': len(self.assignments),
            'num_lecture_rooms': self.validator.num_lecture_rooms,
            'num_comlab_rooms': self.validator.num_comlab_rooms,
        }
        if self.progress_callback:
            self.progress_callback(0, best.fitness, f"Optimization complete! Fitness: {best.fitness}", "[GA]")
        return best, self.best_fitness_history, self.avg_fitness_history, stats

class EnhancedGA(GeneticAlgorithm):
    pass
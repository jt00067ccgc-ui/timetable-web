"""
Genetic Algorithm Engine - OPTIMIZED for SPEED with UNSCHEDULED PENALTY & DETAILED REASONS
UPDATED: Dynamic room creation based on room types from Excel
UPDATED: 70 Lecture Rooms, 8 Computer Labs, 3 Science Labs
UPDATED: Multiple preferred days per instructor
UPDATED: GA decides instructor assignment from eligible instructors
UPDATED: Program name and year level stored in Gene for export
FIXED: No "Unknown" instructor fallback - unscheduled subjects go to conflicts
UPDATED: max_subjects_per_instructor_per_day = 4
UPDATED: max_hours_per_instructor_per_day = 12
UPDATED: Chromosome stores hard_violations, soft_violations, unscheduled_count
FIXED: Added eligible_instructors to Gene dataclass
UPDATED: Stop GA early if unscheduled count does not improve for N generations
NEW: Unscheduled subjects now contribute to fitness penalty
NEW: Detailed reasons for unscheduled subjects (instructor overload, section overload, etc.)
"""

import numpy as np
import random
import re
import time
from typing import List, Dict, Tuple, Optional, Set
from dataclasses import dataclass, field
from copy import deepcopy, copy
import logging
from collections import defaultdict

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Define hard and soft violation keys
HARD_VIOLATION_KEYS = {
    'instructor_double_booking',
    'room_double_booking',
    'room_type_mismatch',
    'instructor_overload',
    'lunch_break_violation',
    'duration_overflow',
    'instructor_not_eligible',
    'section_overlap',
    'unscheduled',  # <-- add unscheduled as hard violation
}
SOFT_VIOLATION_KEYS = {
    'preferred_days_violated',
    'workload_imbalance',
    'section_day_hours_violation',
    'section_day_overload',
}

@dataclass
class Gene:
    instructor: str
    section: str
    subject_code: str
    day_index: int
    time_slot_index: int
    room_id: str
    duration_slots: int
    room_type: str = 'Lecture'
    preferred_days: List[int] = field(default_factory=list)
    requires_comlab: bool = False
    requires_sciencelab: bool = False
    lunch_option: int = 0
    duration_hours: float = 0.0
    program_name: str = ""
    year_level: str = ""
    eligible_instructors: List[str] = field(default_factory=list)

@dataclass
class Chromosome:
    genes: List[Gene] = field(default_factory=list)
    fitness: float = 0.0
    constraint_violations: Dict[str, int] = field(default_factory=dict)
    conflict_details: List[Dict] = field(default_factory=list)
    hard_violations: int = 0
    soft_violations: int = 0
    unscheduled_count: int = 0

_new_obj = object.__new__

def _copy_gene(g):
    """Much faster than copy.copy(); genes only hold plain values / lists that are never mutated in place."""
    n = _new_obj(Gene)
    n.__dict__.update(g.__dict__)
    return n

class ConstraintValidator:
    def __init__(self, config: Dict, assignments: List[Dict] = None):
        self.config = config
        # Ground-truth list of every (section, subject_code) that must be
        # scheduled. Kept here (not on the Chromosome) so "unscheduled" is
        # always recomputed fresh from this fixed list on every fitness call,
        # instead of relying on a conflict_details flag that crossover/mutate
        # can silently drop when they build a brand-new Chromosome object.
        self.assignments = assignments or []
        # instructor name -> preferred day indices (0=Mon ... 5=Sat), shared by every assignment record
        self.instructor_prefs = {}
        for _a in self.assignments:
            if _a.get('instructor_preferences'):
                self.instructor_prefs = _a['instructor_preferences']
                break
        self.num_days = 6
        self.num_slots = config.get('num_time_slots', 26)
        self.rooms = self._init_rooms()
        self.max_load_per_day = config.get('max_load_per_day', 4)
        self.max_hours_per_day = config.get('max_hours_per_day', 8)
        self.min_hours_per_day = config.get('min_hours_per_day', 3)
        
        # --- HARD CONSTRAINTS ---
        self.max_subjects_per_instructor_per_day = 4
        self.max_hours_per_instructor_per_day = 12
        self.max_subjects_per_day_per_section = 5
        
        self.lunch_buffer_slots = config.get('lunch_buffer_slots', 1)
        self.lunch_options = config.get('lunch_options', [
            {'start': 9, 'end': 11, 'label': '11:30 AM - 12:30 PM'},
            {'start': 8, 'end': 10, 'label': '11:00 AM - 12:00 NN'},
            {'start': 10, 'end': 12, 'label': '12:00 NN - 1:00 PM'},
            {'start': 11, 'end': 13, 'label': '12:30 PM - 1:30 PM'},
        ])
        
        self._lunch_slots_cache = {}
        for i in range(len(self.lunch_options)):
            self._lunch_slots_cache[i] = self._compute_lunch_slots(i)
        
        self.penalty_weights = config.get('penalty_weights', {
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
            'unscheduled': 50000,  # <-- added penalty for unscheduled subjects
        })
        self._fitness_cache = {}
    
    def _init_rooms(self) -> Dict[str, str]:
        rooms = {}
        default_counts = {'Lecture': 70, 'ComLab': 8, 'ScienceLab': 3, 'Gym': 2}
        room_counts = self.config.get('room_counts', default_counts)
        if not isinstance(room_counts, dict) or not room_counts:
            raise ValueError('Room quantities must be provided for at least one room type.')

        self.rooms_by_type = defaultdict(list)
        prefixes = {'Lecture': 'L', 'ComLab': 'C', 'ScienceLab': 'SL', 'Gym': 'Gym'}
        for type_index, (room_type, count) in enumerate(room_counts.items(), start=1):
            if not isinstance(room_type, str) or not room_type.strip():
                raise ValueError('Room type names must be non-empty text.')
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError(f'Room quantity for "{room_type}" must be a non-negative whole number.')

            prefix = prefixes.get(room_type)
            if prefix is None:
                slug = re.sub(r'[^A-Za-z0-9]+', '_', room_type).strip('_')[:12] or 'Room'
                prefix = f'R{type_index}_{slug}_'
            self.rooms_by_type[room_type] = []
            for room_number in range(1, count + 1):
                room_id = f'{prefix}{room_number}'
                rooms[room_id] = room_type
                self.rooms_by_type[room_type].append(room_id)
        return rooms
    
    def _compute_lunch_slots(self, lunch_option: int) -> List[int]:
        if 0 <= lunch_option < len(self.lunch_options):
            option = self.lunch_options[lunch_option]
            lunch_slots = list(range(option['start'], option['end']))
            buffer_end = option['end'] + self.lunch_buffer_slots
            buffer_slots = list(range(option['end'], min(buffer_end, self.num_slots)))
            return lunch_slots + buffer_slots
        return list(range(9, 11))
    
    def get_lunch_slots(self, lunch_option: int) -> List[int]:
        return self._lunch_slots_cache.get(lunch_option, list(range(9, 11)))
    
    def get_lunch_label(self, lunch_option: int) -> str:
        if 0 <= lunch_option < len(self.lunch_options):
            return self.lunch_options[lunch_option]['label']
        return '11:30 AM - 12:30 PM'
    
    def is_slot_range_valid(self, start_slot: int, duration_slots: int, lunch_option: int = 0) -> bool:
        end_slot = start_slot + duration_slots
        if end_slot > self.num_slots:
            return False
        lunch_slots = self._lunch_slots_cache.get(lunch_option, [])
        for slot in range(start_slot, end_slot):
            if slot in lunch_slots:
                return False
        return True
    
    def is_lunch_violation(self, gene: Gene) -> bool:
        lunch_slots = self._lunch_slots_cache.get(gene.lunch_option, [])
        for slot in range(gene.time_slot_index, gene.time_slot_index + gene.duration_slots):
            if slot in lunch_slots:
                return True
        return False
    
    def hours_to_slots(self, hours) -> int:
        try:
            hours = float(hours)
        except (ValueError, TypeError):
            hours = 1.0
        return int(hours * 2)
    
    def calculate_fitness(self, chromosome: Chromosome) -> float:
        violations = {
            'instructor_double_booking': 0,
            'room_double_booking': 0,
            'room_type_mismatch': 0,
            'instructor_overload': 0,
            'lunch_break_violation': 0,
            'duration_overflow': 0,
            'preferred_days_violated': 0,
            'workload_imbalance': 0,
            'section_day_hours_violation': 0,
            'section_day_overload': 0,
            'instructor_not_eligible': 0,
            'section_overlap': 0,
        }
        conflict_details = []
        
        instructor_slots = {}
        room_slots = {}
        section_slots = {}
        instructor_daily_hours = defaultdict(float)
        instructor_daily_subjects = defaultdict(int)
        section_day_count = defaultdict(int)
        
        unique_genes = []
        seen_keys = set()
        for gene in chromosome.genes:
            key = (gene.section, gene.subject_code, gene.instructor)
            if key not in seen_keys:
                seen_keys.add(key)
                unique_genes.append(gene)
        
        for gene in unique_genes:
            end_slot = gene.time_slot_index + gene.duration_slots
            if end_slot > self.num_slots:
                violations['duration_overflow'] += 1
                conflict_details.append({'type': 'duration_overflow', 'gene': gene})
            
            if self.is_lunch_violation(gene):
                violations['lunch_break_violation'] += 1
                conflict_details.append({'type': 'lunch_break_violation', 'gene': gene})
            
            if self.rooms.get(gene.room_id) != gene.room_type:
                violations['room_type_mismatch'] += 1
                conflict_details.append({'type': 'room_type_mismatch', 'gene': gene})
            
            if gene.preferred_days and gene.day_index not in gene.preferred_days:
                violations['preferred_days_violated'] += 1
                conflict_details.append({'type': 'preferred_days_violated', 'gene': gene})
            
            ins_pref = self.instructor_prefs.get(gene.instructor)
            if ins_pref and gene.day_index not in ins_pref:
                violations['preferred_days_violated'] += 1
                conflict_details.append({'type': 'preferred_days_violated', 'gene': gene})
            
            # Check instructor eligibility
            if gene.eligible_instructors and gene.instructor not in gene.eligible_instructors:
                violations['instructor_not_eligible'] += 1
                conflict_details.append({'type': 'instructor_not_eligible', 'gene': gene})
            
            key = (gene.section, gene.day_index)
            section_day_count[key] += 1
            if section_day_count[key] > self.max_subjects_per_day_per_section:
                violations['section_day_overload'] += 1
            
            inst_key = (gene.instructor, gene.day_index)
            instructor_daily_hours[inst_key] += gene.duration_hours
            instructor_daily_subjects[inst_key] += 1
            
            # slot bookkeeping with bit masks: one bit per 30-minute slot of a (resource, day)
            start_slot = gene.time_slot_index
            if end_slot > start_slot:
                span = ((1 << (end_slot - start_slot)) - 1) << start_slot
                
                ik = (gene.instructor, gene.day_index)
                prev = instructor_slots.get(ik, 0)
                hit = prev & span
                if hit:
                    n_hit = bin(hit).count('1')
                    violations['instructor_double_booking'] += n_hit
                    conflict_details.extend({'type': 'instructor_double_booking', 'gene': gene} for _ in range(n_hit))
                instructor_slots[ik] = prev | span
                
                sk = (gene.section, gene.day_index)
                prev = section_slots.get(sk, 0)
                hit = prev & span
                if hit:
                    n_hit = bin(hit).count('1')
                    violations['section_overlap'] += n_hit
                    conflict_details.extend({'type': 'section_overlap', 'gene': gene} for _ in range(n_hit))
                section_slots[sk] = prev | span
                
                rk = (gene.room_id, gene.day_index)
                prev = room_slots.get(rk, 0)
                hit = prev & span
                if hit:
                    n_hit = bin(hit).count('1')
                    violations['room_double_booking'] += n_hit
                    conflict_details.extend({'type': 'room_double_booking', 'gene': gene} for _ in range(n_hit))
                room_slots[rk] = prev | span
        
        for (instructor, day), hours in instructor_daily_hours.items():
            if hours > self.max_hours_per_instructor_per_day:
                violations['instructor_overload'] += 1
                conflict_details.append({'type': 'instructor_overload', 'gene': None})
        
        for (instructor, day), count in instructor_daily_subjects.items():
            if count > self.max_subjects_per_instructor_per_day:
                violations['instructor_overload'] += 1
                conflict_details.append({'type': 'instructor_subject_overload', 'gene': None})
        
        total = 0
        for vtype, count in violations.items():
            if vtype in ['section_day_hours_violation', 'section_day_overload']:
                continue
            if count > 0:
                total += self.penalty_weights.get(vtype, 100) * count
        
        # --- UNSCHEDULED PENALTY ---
        # Recomputed from the fixed assignments list every time (ground truth),
        # rather than trusting a carry-over flag on chromosome.conflict_details.
        # A crossover-built child starts with a brand-new, empty conflict_details
        # list, so the old carry-over approach silently "forgot" any subject
        # that had no eligible instructor as soon as one recombination happened -
        # the GUI and fitness would then report 0 unscheduled even though the
        # subject was never actually placed in chromosome.genes. Deriving the
        # count directly from self.assignments vs. the genes actually present
        # makes this correct regardless of chromosome lineage.
        scheduled_keys = set((g.section, g.subject_code) for g in unique_genes)
        unscheduled_entries = []
        for a in self.assignments:
            key = (a.get('section'), a.get('subject_code'))
            if key not in scheduled_keys:
                unscheduled_entries.append({
                    'type': 'unscheduled',
                    'reason': 'no_instructor_or_slot',
                    'detailed_reason': 'no_instructor_or_slot',
                    'gene': None,
                    'section': a.get('section', 'N/A'),
                    'subject': a.get('subject_code', 'N/A'),
                    'instructor': 'N/A',
                    'program_name': a.get('program_name', ''),
                    'year_level': a.get('year_level', ''),
                    'duration_hours': a.get('duration_hours', 'N/A'),
                    'room_type': a.get('room_type', 'N/A'),
                    'msg': f"Could not schedule {a.get('subject_code')} in {a.get('section')}",
                })
        unscheduled_count = len(unscheduled_entries)
        if unscheduled_count > 0:
            total += self.penalty_weights.get('unscheduled', 50000) * unscheduled_count
            violations['unscheduled'] = unscheduled_count
        
        chromosome.constraint_violations = violations
        chromosome.conflict_details = conflict_details + unscheduled_entries
        
        # Compute hard and soft violation counts
        hard = 0
        soft = 0
        for vtype, count in violations.items():
            if vtype in HARD_VIOLATION_KEYS:
                hard += count
            elif vtype in SOFT_VIOLATION_KEYS:
                soft += count
        chromosome.hard_violations = hard
        chromosome.soft_violations = soft
        
        chromosome.unscheduled_count = unscheduled_count
        chromosome.fitness = total
        return total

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
        self.stagnation_limit = config.get('stagnation_limit', 50)
        self.init_mode = config.get('init_mode', 'greedy')
        self.repair_rate = config.get('repair_rate', 1.0)
        
        # NEW: stop if unscheduled count does not improve for this many generations
        self.unscheduled_stagnation_limit = config.get('unscheduled_stagnation_limit', 20)
        
        self.validator = ConstraintValidator(config, assignments)
        self.instructor_prefs = self.validator.instructor_prefs
        self.num_slots = self.validator.num_slots
        self.num_days = 6
        
        rooms = list(self.validator.rooms.keys())
        self.comlab_rooms = [r for r in rooms if self.validator.rooms[r] == 'ComLab']
        self.lecture_rooms = [r for r in rooms if self.validator.rooms[r] == 'Lecture']
        self.sciencelab_rooms = [r for r in rooms if self.validator.rooms[r] == 'ScienceLab']
        self.gym_rooms = [r for r in rooms if self.validator.rooms[r] == 'Gym']
        self.rooms_by_type = self.validator.rooms_by_type
        self._prepare_fast_tables()
        
        self.best_fitness_history = []
        self.avg_fitness_history = []
        self.convergence_generation = None
        self.execution_time = 0
        self.init_time = 0
        self.evolution_time = 0
        self.generations_run = 0
        self.early_stopped = False
        
        num_assignments = len(assignments)
        self.tournament_size = max(3, min(5, num_assignments // 20))
        
        # NOTE: no fixed random.seed() here on purpose. Each GeneticAlgorithm
        # instance must draw its own independent random sequence so that the
        # 30 independent runs per test scenario (see Chapter III) are
        # genuinely stochastic - identical seeding every run would make every
        # run produce the exact same schedule, collapsing the standard
        # deviation in Table 5 to zero and invalidating the mean/SD/min/max
        # statistics the methodology depends on.
        
        logger.info("=" * 60)
        logger.info("OPTIMIZED GA - FAST INITIALIZATION")
        logger.info("=" * 60)
        logger.info(f"   Population: {self.population_size}")
        logger.info(f"   Generations: {self.max_generations}")
        logger.info(f"   Assignments: {num_assignments}")
        logger.info("=" * 60)
    
    def _prepare_fast_tables(self):
        """Lookup tables so repair / random initialization avoid recomputing the same things."""
        v = self.validator
        self._room_ids = list(v.rooms.keys())
        self._room_index = {r: i for i, r in enumerate(self._room_ids)}
        self._room_type_idx = {
            room_type: [self._room_index[room] for room in room_ids]
            for room_type, room_ids in v.rooms_by_type.items()
        }
        self._lunch_mask = {}
        for opt, slots in v._lunch_slots_cache.items():
            m = 0
            for sl in slots:
                m |= 1 << sl
            self._lunch_mask[opt] = m
        self._valid_slot_cache = {}
        self._rand_plan = None
    
    def _default_callback(self, gen, fitness, message, ga_type="[GA]"):
        logger.info(f"{ga_type} Gen {gen}: Fitness={fitness:.2f} - {message}")
    
    def _get_room_number(self, room_id: str) -> int:
        match = re.search(r'\d+$', room_id)
        return int(match.group()) if match else 0
    
    def _get_rooms_for_assignment(self, assignment: Dict) -> List[str]:
        room_type = assignment.get('room_type', 'Lecture')
        if assignment.get('requires_sciencelab'):
            room_type = 'ScienceLab'
        elif assignment.get('requires_comlab'):
            room_type = 'ComLab'
        return self.rooms_by_type.get(room_type, [])
    
    @staticmethod
    def _is_slot_free(arr: bytearray, slot: int, duration: int) -> bool:
        for s in range(slot, slot + duration):
            if s >= len(arr) or arr[s]:
                return False
        return True
    
    @staticmethod
    def _reserve_slots(arr: bytearray, slot: int, duration: int) -> None:
        for s in range(slot, slot + duration):
            if s < len(arr):
                arr[s] = 1
    
    def _find_best_slot_fast(self, assignment: Dict, section: str, instructor: str,
                              duration_slots: int, duration_hours: float,
                              pref_days: List[int], lunch_option: int, lunch_slots: List[int],
                              instructor_usage: Dict, room_usage: Dict,
                              instructor_subject_count: Dict, instructor_hours: Dict,
                              section_day_count: Dict, section_usage: Dict = None) -> Tuple[bool, int, int, str, str]:
        eligible_rooms = self._get_rooms_for_assignment(assignment)
        if not eligible_rooms:
            return False, 0, 0, '', 'no_room_available'
        
        days_to_try = pref_days if pref_days else list(range(6))
        if not pref_days:
            random.shuffle(days_to_try)
        
        for day in days_to_try:
            inst_key = (instructor, day)
            
            if instructor_subject_count[inst_key] >= self.validator.max_subjects_per_instructor_per_day:
                continue
            if instructor_hours[inst_key] + duration_hours > self.validator.max_hours_per_instructor_per_day:
                continue
            
            section_key = (section, day)
            if section_day_count[section_key] >= self.validator.max_subjects_per_day_per_section:
                continue
            
            if inst_key not in instructor_usage:
                instructor_usage[inst_key] = bytearray(self.num_slots)
            inst_arr = instructor_usage[inst_key]
            
            slot_order = list(range(self.num_slots - duration_slots + 1))
            random.shuffle(slot_order)
            
            for slot in slot_order:
                skip = False
                for s in range(slot, slot + duration_slots):
                    if s in lunch_slots:
                        skip = True
                        break
                if skip:
                    continue
                
                if not self._is_slot_free(inst_arr, slot, duration_slots):
                    continue
                
                if section_usage is not None:
                    if (section, day) not in section_usage:
                        section_usage[(section, day)] = bytearray(self.num_slots)
                    if not self._is_slot_free(section_usage[(section, day)], slot, duration_slots):
                        continue
                
                for room in eligible_rooms:
                    if self._is_slot_free(room_usage[room][day], slot, duration_slots):
                        return True, day, slot, room, None
        
        return False, 0, 0, '', 'no_slot'
    
    def _determine_failure_reason(self, assignment: Dict, section: str, duration_hours: float,
                                   duration_slots: int, eligible_instructors: List[str],
                                   instructor_subject_count: Dict, instructor_hours: Dict,
                                   section_day_count: Dict, lunch_option: int) -> str:
        """
        Analyze why the subject could not be placed.
        Returns a string reason.
        """
        # Check if there is any instructor that could potentially teach it on any day
        # considering only the hard constraints (not room or time slot conflicts).
        # We'll look for the most limiting factor.
        
        # 1. Check if section is overloaded on all days
        all_section_overloaded = True
        for day in range(6):
            if section_day_count[(section, day)] < self.validator.max_subjects_per_day_per_section:
                all_section_overloaded = False
                break
        if all_section_overloaded:
            return f"section_overload (max {self.validator.max_subjects_per_day_per_section} subjects/day)"
        
        # 2. Check if all instructors are overloaded on all days
        all_instructors_overloaded_subject = True
        all_instructors_overloaded_hours = True
        any_room_available = False
        
        # Check room availability: if no rooms of required type exist
        eligible_rooms = self._get_rooms_for_assignment(assignment)
        if not eligible_rooms:
            return "no_room_available (no room of required type exists)"
        
        # For each instructor, check if there's any day where they are not overloaded
        for instructor in eligible_instructors:
            has_available_day = False
            for day in range(6):
                inst_key = (instructor, day)
                if (instructor_subject_count[inst_key] < self.validator.max_subjects_per_instructor_per_day and
                    instructor_hours[inst_key] + duration_hours <= self.validator.max_hours_per_instructor_per_day):
                    has_available_day = True
                    break
            if has_available_day:
                all_instructors_overloaded_subject = False
                all_instructors_overloaded_hours = False
                # At least one instructor has some free day; now check if lunch conflict might be the only blocker
                # but we'll check later.
                break
            else:
                # Check if it's subject count or hours
                for day in range(6):
                    inst_key = (instructor, day)
                    if instructor_subject_count[inst_key] >= self.validator.max_subjects_per_instructor_per_day:
                        pass # it's subject overload
                    if instructor_hours[inst_key] + duration_hours > self.validator.max_hours_per_instructor_per_day:
                        pass # it's hours overload
        
        if all_instructors_overloaded_subject:
            return f"instructors_subject_overload (max {self.validator.max_subjects_per_instructor_per_day} subjects/day)"
        if all_instructors_overloaded_hours:
            return f"instructors_hours_overload (max {self.validator.max_hours_per_instructor_per_day} hours/day)"
        
        # 3. Check lunch conflict: see if there is any possible slot that doesn't conflict with lunch
        lunch_slots = self.validator.get_lunch_slots(lunch_option)
        any_slot_without_lunch = False
        for slot in range(self.num_slots - duration_slots + 1):
            conflict = False
            for s in range(slot, slot + duration_slots):
                if s in lunch_slots:
                    conflict = True
                    break
            if not conflict:
                any_slot_without_lunch = True
                break
        if not any_slot_without_lunch:
            return "lunch_conflict (no slot outside lunch period)"
        
        # 4. Check room availability: for the eligible rooms, see if any have free slots on any day
        # This is more complex; we'll assume if we got here, it's a combination of factors.
        # We'll return a generic "no_available_slot_combination"
        return "no_available_slot_combination (instructor+section+room+time constraints)"
    
    def _create_individual_fast(self) -> Chromosome:
        genes: List[Gene] = []
        conflicts: List[Dict] = []
        
        instructor_usage: Dict[Tuple[str, int], bytearray] = {}
        room_usage: Dict[str, List[bytearray]] = {}
        
        for room in self._room_ids:
            room_usage[room] = [bytearray(self.num_slots) for _ in range(self.num_days)]
        
        section_assignments = defaultdict(list)
        for assignment in self.assignments:
            section_assignments[assignment['section']].append(assignment)
        
        num_lunch = len(self.validator.lunch_options)
        section_lunch = {section: random.randint(0, num_lunch - 1) for section in section_assignments}
        
        placed_subjects: Set[Tuple[str, str]] = set()
        instructor_subject_count: Dict[Tuple[str, int], int] = defaultdict(int)
        instructor_hours: Dict[Tuple[str, int], float] = defaultdict(float)
        section_day_count: Dict[Tuple[str, int], int] = defaultdict(int)
        section_usage: Dict[Tuple[str, int], bytearray] = {}
        
        for section, assignments_list in section_assignments.items():
            lunch_option = section_lunch[section]
            lunch_slots = self.validator.get_lunch_slots(lunch_option)
            
            assignments_list = sorted(
                assignments_list,
                key=lambda x: x.get('duration_hours', 1),
                reverse=True
            )
            
            for assignment in assignments_list:
                subject_key = (section, assignment['subject_code'])
                if subject_key in placed_subjects:
                    continue
                
                duration_hours = float(assignment.get('duration_hours', 1))
                duration_slots = self.validator.hours_to_slots(duration_hours)
                pref_days = assignment.get('preferred_days', [])
                eligible_instructors = assignment.get('eligible_instructors', [])
                
                if not eligible_instructors:
                    conflicts.append({
                        'type': 'unscheduled',
                        'reason': 'no_instructor_available',
                        'section': section,
                        'subject': assignment['subject_code'],
                        'duration_hours': duration_hours,
                        'room_type': assignment.get('room_type', 'Lecture'),
                        'program_name': assignment.get('program_name', ''),
                        'year_level': assignment.get('year_level', ''),
                        'msg': f"No instructor can teach {assignment['subject_code']} in {section}"
                    })
                    continue
                
                random.shuffle(eligible_instructors)
                
                assigned = False
                for instructor in eligible_instructors:
                    found, day, slot, room, reason = self._find_best_slot_fast(
                        assignment, section, instructor, duration_slots, duration_hours,
                        pref_days, lunch_option, lunch_slots,
                        instructor_usage, room_usage,
                        instructor_subject_count, instructor_hours,
                        section_day_count, section_usage
                    )
                    
                    if found:
                        inst_key = (instructor, day)
                        if inst_key not in instructor_usage:
                            instructor_usage[inst_key] = bytearray(self.num_slots)
                        self._reserve_slots(instructor_usage[inst_key], slot, duration_slots)
                        self._reserve_slots(room_usage[room][day], slot, duration_slots)
                        if (section, day) not in section_usage:
                            section_usage[(section, day)] = bytearray(self.num_slots)
                        self._reserve_slots(section_usage[(section, day)], slot, duration_slots)
                        
                        instructor_subject_count[inst_key] += 1
                        instructor_hours[inst_key] += duration_hours
                        section_day_count[(section, day)] += 1
                        
                        genes.append(Gene(
                            instructor=instructor,
                            section=section,
                            subject_code=assignment['subject_code'],
                            day_index=day,
                            time_slot_index=slot,
                            room_id=room,
                            duration_slots=duration_slots,
                            room_type=assignment.get('room_type', 'Lecture'),
                            preferred_days=pref_days,
                            requires_comlab=assignment.get('requires_comlab', False),
                            requires_sciencelab=assignment.get('requires_sciencelab', False),
                            lunch_option=lunch_option,
                            duration_hours=duration_hours,
                            program_name=assignment.get('program_name', ''),
                            year_level=assignment.get('year_level', ''),
                            eligible_instructors=eligible_instructors,
                        ))
                        placed_subjects.add(subject_key)
                        assigned = True
                        break
                
                if not assigned:
                    # Determine detailed reason
                    detailed_reason = self._determine_failure_reason(
                        assignment, section, duration_hours, duration_slots,
                        eligible_instructors,
                        instructor_subject_count, instructor_hours,
                        section_day_count, lunch_option
                    )
                    
                    conflicts.append({
                        'type': 'unscheduled',
                        'reason': 'no_available_slot',  # keep for backward compatibility
                        'detailed_reason': detailed_reason,  # store detailed reason
                        'section': section,
                        'subject': assignment['subject_code'],
                        'duration_hours': duration_hours,
                        'room_type': assignment.get('room_type', 'Lecture'),
                        'eligible_instructors': eligible_instructors,
                        'program_name': assignment.get('program_name', ''),
                        'year_level': assignment.get('year_level', ''),
                        'msg': f"Could not schedule {assignment['subject_code']} in {section}: {detailed_reason}"
                    })
        
        chromosome = Chromosome(genes=genes)
        
        for conflict in conflicts:
            chromosome.conflict_details.append({
                'type': conflict['type'],
                'reason': conflict.get('reason', 'unknown'),
                'detailed_reason': conflict.get('detailed_reason', conflict.get('reason', 'unknown')),
                'gene': None,
                'section': conflict.get('section', 'N/A'),
                'subject': conflict.get('subject', 'N/A'),
                'instructor': 'N/A',
                'program_name': conflict.get('program_name', ''),
                'year_level': conflict.get('year_level', ''),
                'msg': conflict.get('msg', '')
            })
        
        chromosome.fitness = self.validator.calculate_fitness(chromosome)
        return chromosome
    
    def _create_individual_random(self) -> Chromosome:
        """Constraint-aware random initialization: every gene is domain-valid (eligible instructor,
        correct room type, day from the preferred days when given, start slot that fits the duration
        and avoids the section's lunch break) but double-booking is NOT checked - the GA must resolve it.
        Fitness is not computed here; evaluate_population() scores the whole population once per generation."""
        if self._rand_plan is None:
            plan = []
            for assignment in self.assignments:
                eligible = assignment.get('eligible_instructors', [])
                if not eligible:
                    continue
                dh = float(assignment.get('duration_hours', 1))
                plan.append((assignment, assignment['section'], eligible, dh,
                             self.validator.hours_to_slots(dh),
                             assignment.get('preferred_days', []),
                             self._get_rooms_for_assignment(assignment)))
            self._rand_plan = [entry for entry in plan if entry[-1]]
        
        genes: List[Gene] = []
        section_lunch = {}
        num_lunch = len(self.validator.lunch_options)
        rand = random.random
        for assignment, section, eligible, dh, ds, pref_days, rooms in self._rand_plan:
            lunch_option = section_lunch.get(section)
            if lunch_option is None:
                lunch_option = section_lunch[section] = random.randint(0, num_lunch - 1)
            key = (ds, lunch_option)
            valid_slots = self._valid_slot_cache.get(key)
            if valid_slots is None:
                valid_slots = [sl for sl in range(self.num_slots - ds + 1)
                               if self.validator.is_slot_range_valid(sl, ds, lunch_option)]
                self._valid_slot_cache[key] = valid_slots
            ins = eligible[int(rand() * len(eligible))]
            ip = self.instructor_prefs.get(ins) or pref_days
            genes.append(Gene(
                instructor=ins,
                section=section,
                subject_code=assignment['subject_code'],
                day_index=ip[int(rand() * len(ip))] if ip else int(rand() * 6),
                time_slot_index=valid_slots[int(rand() * len(valid_slots))],
                room_id=rooms[int(rand() * len(rooms))],
                duration_slots=ds,
                room_type=assignment.get('room_type', 'Lecture'),
                preferred_days=pref_days,
                requires_comlab=assignment.get('requires_comlab', False),
                requires_sciencelab=assignment.get('requires_sciencelab', False),
                lunch_option=lunch_option,
                duration_hours=dh,
                program_name=assignment.get('program_name', ''),
                year_level=assignment.get('year_level', ''),
                eligible_instructors=eligible,
            ))
        return Chromosome(genes=genes)
    
    def initialize_population(self) -> List[Chromosome]:
        population = []
        total = self.population_size
        
        init_start = time.time()
        
        for i in range(total):
            chromo = self._create_individual_random() if self.init_mode == 'random' else self._create_individual_fast()
            population.append(chromo)
            
            if i % max(1, total // 10) == 0 or i == total - 1:
                progress = int((i + 1) / total * 100)
                elapsed = time.time() - init_start
                if self.progress_callback:
                    self.progress_callback(0, 0, 
                        f"⏳ Initializing: {progress}% ({i+1}/{total}) - {elapsed:.1f}s elapsed", 
                        "[INIT]")
                logger.info(f"Initialized {i+1}/{total} - {elapsed:.1f}s")
        
        return population
    
    def evaluate_population(self, population: List[Chromosome]) -> List[Chromosome]:
        for c in population:
            c.fitness = self.validator.calculate_fitness(c)
        return population
    
    @staticmethod
    def _clone(c: Chromosome) -> Chromosome:
        """Fast copy: genes are copied one level deep (their list fields are never mutated in place)."""
        n = Chromosome(genes=[_copy_gene(g) for g in c.genes], fitness=c.fitness)
        n.constraint_violations = dict(c.constraint_violations)
        n.hard_violations = c.hard_violations
        n.soft_violations = c.soft_violations
        n.unscheduled_count = c.unscheduled_count
        return n
    
    def select_parent(self, population: List[Chromosome]) -> Chromosome:
        tournament = random.sample(population, self.tournament_size)
        return min(tournament, key=lambda x: x.fitness)
    
    def crossover(self, p1: Chromosome, p2: Chromosome) -> Chromosome:
        if random.random() > self.crossover_rate:
            return self._clone(p1 if p1.fitness < p2.fitness else p2)
        
        better = p1 if p1.fitness < p2.fitness else p2
        worse = p2 if p1.fitness < p2.fitness else p1
        
        # NOTE: individuals can have different numbers of genes, since
        # _create_individual_fast() drops any subject it fails to schedule.
        # Pairing genes by list index (as before) breaks as soon as one
        # parent has fewer genes than the other -> IndexError: list index
        # out of range. Match by (section, subject_code) instead so a
        # length mismatch can never cause an out-of-bounds access.
        better_map = {(g.section, g.subject_code): g for g in better.genes}
        worse_map = {(g.section, g.subject_code): g for g in worse.genes}
        
        all_keys = list(better_map.keys())
        for key in worse_map:
            if key not in better_map:
                all_keys.append(key)
        
        child_genes = []
        for key in all_keys:
            b_gene = better_map.get(key)
            w_gene = worse_map.get(key)
            if b_gene is not None and w_gene is not None:
                child_genes.append(_copy_gene(b_gene if random.random() < 0.65 else w_gene))
            elif b_gene is not None:
                child_genes.append(_copy_gene(b_gene))
            else:
                child_genes.append(_copy_gene(w_gene))
        
        child = Chromosome(genes=child_genes)
        return child
    
    def mutate(self, chromosome: Chromosome, generation: int = 0, stagnated: bool = False) -> Chromosome:
        # adaptive mutation: the per-gene rate rises by 50 percent while the search has stagnated
        rate = self.mutation_rate * (1.5 if stagnated else 1.0)
        
        mutated = self._clone(chromosome)
        for gene in mutated.genes:
            if random.random() < rate:
                mut_type = random.choices(['day', 'time', 'room', 'instructor'], weights=[0.25, 0.30, 0.20, 0.25])[0]
                if mut_type == 'instructor':
                    if gene.eligible_instructors:
                        gene.instructor = random.choice(gene.eligible_instructors)
                        ip = self.instructor_prefs.get(gene.instructor)
                        if ip and gene.day_index not in ip:
                            gene.day_index = random.choice(ip)
                elif mut_type == 'day':
                    pool = self.instructor_prefs.get(gene.instructor) or gene.preferred_days
                    if pool and random.random() < 0.8:
                        gene.day_index = random.choice(pool)
                    else:
                        gene.day_index = random.randint(0, 5)
                elif mut_type == 'time':
                    lunch_option = gene.lunch_option
                    valid_slots = []
                    for slot in range(self.num_slots - gene.duration_slots + 1):
                        if self.validator.is_slot_range_valid(slot, gene.duration_slots, lunch_option):
                            valid_slots.append(slot)
                    if valid_slots:
                        gene.time_slot_index = random.choice(valid_slots)
                elif mut_type == 'room':
                    eligible_rooms = self.rooms_by_type.get(gene.room_type, [])
                    if eligible_rooms:
                        gene.room_id = random.choice(eligible_rooms)
        
        return mutated
    
    def _repair(self, chromosome: Chromosome, tries: int = 40) -> Chromosome:
        """Conflict-directed repair with lower-numbered-room-first allocation.
        Every class is (re)placed in random order: it keeps its day/time/instructor when the instructor
        and the section are free and the instructor's daily limits allow it; its room is always the
        lowest-numbered free room of the required type. Classes that cannot be kept are moved to a free
        day/time (and, if needed, another eligible instructor), favoring their preferred days.
        Occupancy is tracked with bit masks (one bit per 30-minute slot)."""
        genes = chromosome.genes
        num_slots = self.num_slots
        room_ids = self._room_ids
        lunch_mask = self._lunch_mask
        max_n = self.validator.max_subjects_per_instructor_per_day
        max_h = self.validator.max_hours_per_instructor_per_day
        rand = random.random
        iprefs = self.instructor_prefs
        inst_mask, sec_mask = {}, {}
        inst_cnt, inst_hrs = {}, {}
        day_rooms = [[0] * len(room_ids) for _ in range(6)]
        
        def rooms_of(g):
            return self._room_type_idx.get(g.room_type, [])
        
        order = list(range(len(genes)))
        random.shuffle(order)
        clashing = []
        for i in order:
            g = genes[i]
            st = g.time_slot_index
            d = g.duration_slots
            if st >= 0 and st + d <= num_slots:
                span = ((1 << d) - 1) << st
                day = g.day_index
                ik = (g.instructor, day)
                sk = (g.section, day)
                if (inst_cnt.get(ik, 0) < max_n and inst_hrs.get(ik, 0.0) + g.duration_hours <= max_h
                        and not (inst_mask.get(ik, 0) & span) and not (sec_mask.get(sk, 0) & span)
                        and (not iprefs.get(g.instructor) or day in iprefs[g.instructor])):
                    masks = day_rooms[day]
                    for ri in rooms_of(g):
                        if not (masks[ri] & span):
                            masks[ri] |= span
                            inst_mask[ik] = inst_mask.get(ik, 0) | span
                            sec_mask[sk] = sec_mask.get(sk, 0) | span
                            inst_cnt[ik] = inst_cnt.get(ik, 0) + 1
                            inst_hrs[ik] = inst_hrs.get(ik, 0.0) + g.duration_hours
                            g.room_id = room_ids[ri]
                            break
                    else:
                        clashing.append(i)
                    continue
            clashing.append(i)
        
        for i in clashing:
            g = genes[i]
            d = g.duration_slots
            last_start = num_slots - d
            base = (1 << d) - 1
            lm = lunch_mask.get(g.lunch_option, 0)
            pdays = g.preferred_days
            elig = g.eligible_instructors
            ridx = rooms_of(g)
            placed = False
            if last_start >= 0:
                strict_tries = int(tries * 0.7)   # first tries respect the instructor's preferred days, the rest only avoid conflicts
                for ti in range(tries):
                    ins = g.instructor if (rand() < 0.5 or not elig) else elig[int(rand() * len(elig))]
                    ip = iprefs.get(ins) or pdays
                    day = ip[int(rand() * len(ip))] if (ip and rand() < 0.85) else int(rand() * 6)
                    if ti < strict_tries and iprefs.get(ins) and day not in iprefs[ins]:
                        continue
                    st = int(rand() * (last_start + 1))
                    span = base << st
                    if span & lm:
                        continue
                    ik = (ins, day)
                    sk = (g.section, day)
                    if inst_cnt.get(ik, 0) >= max_n or inst_hrs.get(ik, 0.0) + g.duration_hours > max_h:
                        continue
                    if (inst_mask.get(ik, 0) & span) or (sec_mask.get(sk, 0) & span):
                        continue
                    masks = day_rooms[day]
                    for ri in ridx:
                        if not (masks[ri] & span):
                            masks[ri] |= span
                            inst_mask[ik] = inst_mask.get(ik, 0) | span
                            sec_mask[sk] = sec_mask.get(sk, 0) | span
                            inst_cnt[ik] = inst_cnt.get(ik, 0) + 1
                            inst_hrs[ik] = inst_hrs.get(ik, 0.0) + g.duration_hours
                            g.instructor, g.day_index, g.time_slot_index, g.room_id = ins, day, st, room_ids[ri]
                            placed = True
                            break
                    if placed:
                        break
            if not placed:
                ri = self._room_index.get(g.room_id)
                st0 = min(g.time_slot_index, last_start)
                if ri is not None and st0 >= 0 and 0 <= g.day_index < 6:
                    day_rooms[g.day_index][ri] |= base << st0
        return chromosome
    
    def evolve(self) -> Tuple[Chromosome, List[float], List[float], Dict]:
        start_time = time.time()
        
        if self.progress_callback:
            self.progress_callback(0, 0, "🚀 Initializing population (fast)...", "[INIT]")
        
        init_start = time.time()
        population = self.initialize_population()
        self.init_time = time.time() - init_start
        
        if self.progress_callback:
            self.progress_callback(0, 0, f"✅ Population initialized in {self.init_time:.2f}s", "[INIT]")
        
        self.best_fitness_history = []
        self.avg_fitness_history = []
        self.convergence_generation = None
        self.generations_run = 0
        best_so_far = float('inf')
        last_improvement_gen = 1
        stagnation_count = 0
        
        perfect = False
        evolution_start = time.time()
        
        for gen in range(self.max_generations):
            population = self.evaluate_population(population)
            population.sort(key=lambda x: x.fitness)
            best = population[0]
            
            self.generations_run = gen + 1
            if getattr(self, 'stop_requested', False):
                break
            if best.fitness < best_so_far:
                best_so_far = best.fitness
                last_improvement_gen = gen + 1
                stagnation_count = 0
            else:
                stagnation_count += 1
            stagnated = stagnation_count >= self.stagnation_limit
            self.best_fitness_history.append(best.fitness)
            self.avg_fitness_history.append(np.mean([c.fitness for c in population[:20]]))
            
            # Use hard_violations and soft_violations from best
            hard = best.hard_violations
            soft = best.soft_violations
            unscheduled = best.unscheduled_count
            
            if self.progress_callback:
                status_msg = f"Hard: {hard}, Soft: {soft}"
                if unscheduled > 0:
                    status_msg += f", ⚠️ Unscheduled: {unscheduled}"
                self.progress_callback(gen+1, best.fitness, status_msg, "[GA]")
            
            # Only stop early once a truly perfect schedule is found (no hard
            # violations, no soft violations, nothing unscheduled). With the
            # parameters now fixed at a generous 700-generation ceiling for
            # every scenario, there is no need to give up early on fitness
            # or unscheduled-count stagnation - just let it run the full
            # budget so it keeps searching for a perfect schedule.
            if best.fitness == 0 and unscheduled == 0:
                perfect = True
                self.early_stopped = True
                self.convergence_generation = gen+1
                if self.progress_callback:
                    self.progress_callback(gen+1, 0, "🎉 PERFECT SCHEDULE FOUND! Stopping early.", "[GA]")
                break
            
            next_pop = [self._clone(c) for c in population[:self.elite_count]]
            while len(next_pop) < self.population_size:
                p1 = self.select_parent(population)
                p2 = self.select_parent(population)
                child = self.crossover(p1, p2)
                if random.random() < self.mutation_rate:
                    child = self.mutate(child, gen, stagnated)
                if random.random() < self.repair_rate:
                    child = self._repair(child)
                next_pop.append(child)
            population = next_pop
        
        self.evolution_time = time.time() - evolution_start
        if self.convergence_generation is None:
            self.convergence_generation = last_improvement_gen
        
        if not perfect:   # after a perfect schedule the population is already evaluated and sorted
            population = self.evaluate_population(population)
            population.sort(key=lambda x: x.fitness)
        best = population[0]
        self.execution_time = time.time() - start_time
        
        stats = {
            'execution_time': self.execution_time,
            'init_time': self.init_time,
            'evolution_time': self.evolution_time,
            'convergence_generation': self.convergence_generation,
            'final_fitness': best.fitness,
            'generations_run': self.generations_run,
            'early_stopped': self.early_stopped,
            'population_size': self.population_size,
            'max_generations': self.max_generations,
            'num_assignments': len(self.assignments),
            'scheduled_subjects': len(best.genes),
            'unscheduled_subjects': best.unscheduled_count,
        }
        
        if self.progress_callback:
            complete_msg = f"✅ Complete! Scheduled: {len(best.genes)}, Hard: {best.hard_violations}, Soft: {best.soft_violations}, Time: {self.execution_time:.2f}s"
            if best.unscheduled_count > 0:
                complete_msg = f"✅ Complete! Scheduled: {len(best.genes)}, ⚠️ Unscheduled: {best.unscheduled_count}, Hard: {best.hard_violations}, Soft: {best.soft_violations}, Time: {self.execution_time:.2f}s"
            self.progress_callback(0, best.fitness, complete_msg, "[GA]")
        
        return best, self.best_fitness_history, self.avg_fitness_history, stats

class EnhancedGA(GeneticAlgorithm):
    pass
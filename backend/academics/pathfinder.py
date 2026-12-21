"""
academics/pathfinder.py

Pure-Python Slack-Aware CPM graduation path engine.
Zero Django ORM imports and zero hardcoded bylaw/date defaults;
all policy numbers and term anchors must be injected by pathfinder_adapter.py.
"""
from collections import defaultdict
from collections.abc import Callable
import math
from typing import Any



def _require(mapping: dict[str, Any], key: str, label: str = "input") -> Any:
    # fails loudly with a KeyError if a required policy value or input field is missing or None
    if key not in mapping or mapping[key] is None:
        raise KeyError(f"Missing required pathfinder {label}: '{key}'")
    return mapping[key]


def _next_term(academic_year: int, term: str) -> tuple[int, str]:
    # advances from fall to spring of the same academic year, or spring/summer to next year's fall
    if term == "fall":
        return academic_year, "spring"
    return academic_year + 1, "fall"


def _term_label(academic_year: int, term: str) -> str:
    # formats term label to match Semester.label (e.g. "2026/2027 fall")
    return f"{academic_year}/{academic_year + 1} {term}"


def _build_graph(courses: list[dict], has_department: bool) -> tuple[dict, dict]:
    # keeps active courses in the student's scope and maps each prerequisite to the courses it unlocks
    course_map = {}
    for course in courses:
        if not course.get("is_active", True):
            continue
        if not has_department and course["requirement_group"] == "department":
            continue
        course_map[course["code"]] = course

    unlocks_map = defaultdict(set)
    for code, course in course_map.items():
        for and_group in course.get("prerequisite_groups", []):
            for prereq in and_group:
                if prereq in course_map:
                    unlocks_map[prereq].add(code)

    return course_map, unlocks_map


def _prereqs_met(course: dict, satisfied_codes: set[str]) -> bool:
    # checks if at least one AND-group of prerequisites is completely satisfied
    groups = course.get("prerequisite_groups", [])
    if not groups:
        return True
    return any(all(req in satisfied_codes for req in and_group) for and_group in groups)


def _is_course_eligible(
    course: dict,
    satisfied_codes: set[str],
    current_level: int,
    earned_hours: int,
    term_type: str,
    elective_hours_left: dict[str, int],
) -> bool:
    # checks term availability, level standing, earned hours, remaining elective hours, and prerequisites
    if course["typical_term"] not in (term_type, "both"):
        return False
    if current_level < course["min_level"]:
        return False
    if earned_hours < course["min_earned_hours"]:
        return False
    if course["requirement_type"] == "elective":
        group = course["requirement_group"]
        if elective_hours_left.get(group, 0) <= 0:
            return False
    return _prereqs_met(course, satisfied_codes)


def _get_chain_depth(
    code: str,
    unlocks_map: dict,
    course_map: dict,
    memo: dict,
    last_term: str | None = None,
    remaining_codes: set[str] | None = None,
    satisfied_codes: set[str] | None = None,
    electives_left: dict[str, int] | None = None,
) -> int:
    # calculates how many downstream terms of subjects depend on this subject
    key = (code, last_term)
    if key in memo:
        return memo[key]
    children = unlocks_map.get(code, set())
    if remaining_codes is not None and satisfied_codes is not None:
        children = [
            c for c in children
            if c in remaining_codes
            and not _prereqs_met(course_map[c], satisfied_codes)
            and (
                course_map[c]["requirement_type"] != "elective"
                or (electives_left or {}).get(course_map[c]["requirement_group"], 0) > 0
            )
        ]
    p_term = course_map[code]["typical_term"]
    if not children:
        memo[key] = 1 if (last_term and p_term in ("fall", "spring") and p_term != last_term) else 0
    else:
        memo[key] = max(
            (2 if p_term in ("fall", "spring") and p_term == course_map[c]["typical_term"] else 1)
            + _get_chain_depth(
                c, unlocks_map, course_map, memo, last_term,
                remaining_codes, satisfied_codes, electives_left,
            )
            for c in children
        )
    return memo[key]


def _get_course_slack(
    code: str,
    unlocks_map: dict,
    course_map: dict,
    memo: dict,
    terms_budget: int,
    last_term: str | None = None,
    remaining_codes: set[str] | None = None,
    satisfied_codes: set[str] | None = None,
    electives_left: dict[str, int] | None = None,
) -> int:
    # calculates how many terms this subject can be delayed without pushing graduation past the budget
    depth = _get_chain_depth(
        code, unlocks_map, course_map, memo, last_term,
        remaining_codes, satisfied_codes, electives_left,
    )
    return max(0, terms_budget - (depth + 1))


def _estimate_min_terms_left(
    remaining: list[dict],
    course_map: dict,
    unlocks_map: dict,
    satisfied: set[str],
    electives_left: dict[str, int],
    term_type: str,
    earned_hours: int,
    current_level: int,
    level_thresholds: dict,
    level_slack: int,
    credit_cap: int,
) -> int:
    # admissible lower bound on remaining regular terms using credits, gates, and prereq chains
    if credit_cap <= 0:
        return 1
    rem_codes = {c["code"] for c in remaining}
    total_hours = (
        sum(c["credits"] for c in remaining if c["requirement_type"] == "compulsory")
        + sum(max(0, h) for h in electives_left.values())
    )
    bound = math.ceil(total_hours / credit_cap) if total_hours > 0 else 0
    thresholds_by_lvl = {int(lvl): int(mins) for lvl, mins in level_thresholds.items()}
    memo = {}
    for c in remaining:
        if c["requirement_type"] != "compulsory":
            continue
        lvl_need = (
            max(0, thresholds_by_lvl.get(c["min_level"], 0) - level_slack)
            if current_level < c["min_level"]
            else 0
        )
        hours_gate = max(c["min_earned_hours"], lvl_need)
        if hours_gate > earned_hours:
            earliest = math.ceil((hours_gate - earned_hours) / credit_cap)
        elif _prereqs_met(c, satisfied):
            earliest = 0
        else:
            continue
        landing = term_type if earliest % 2 == 0 else ("spring" if term_type == "fall" else "fall")
        if c["typical_term"] in ("fall", "spring") and c["typical_term"] != landing:
            earliest += 1
        depth = _get_chain_depth(
            c["code"], unlocks_map, course_map, memo, None,
            rem_codes, satisfied, electives_left,
        )
        bound = max(bound, earliest + depth + 1)
    return max(1, bound)

def _get_category_slack(
    group: str,
    hours_left: int,
    remaining_courses: list[dict],
    current_term: str,
    terms_budget: int,
    course_term: str = "both",
) -> int:
    # calculates how critical taking an elective from this group is before running out of terms
    if hours_left <= 0:
        return terms_budget
    pool = [c for c in remaining_courses if c["requirement_type"] == "elective" and c["requirement_group"] == group]
    if not pool:
        return 0

    pool_credits = sorted((c["credits"] for c in pool), reverse=True)
    if sum(pool_credits) < hours_left:
        return 0
    subjects_needed = 0
    covered_hours = 0
    for cred in pool_credits:
        if covered_hours >= hours_left:
            break
        covered_hours += cred
        subjects_needed += 1

    fall_supply = len([c for c in pool if c["typical_term"] in ("fall", "both")])
    spring_supply = len([c for c in pool if c["typical_term"] in ("spring", "both")])

    fall_terms_left = (terms_budget + 1) // 2 if current_term == "fall" else terms_budget // 2
    spring_terms_left = (terms_budget + 1) // 2 if current_term == "spring" else terms_budget // 2

    overall_slack = terms_budget - (subjects_needed + 1) // 2
    fall_forced = max(0, subjects_needed - spring_supply)
    spring_forced = max(0, subjects_needed - fall_supply)
    fall_slack = terms_budget if fall_forced == 0 else fall_terms_left - (fall_forced + 1) // 2
    spring_slack = terms_budget if spring_forced == 0 else spring_terms_left - (spring_forced + 1) // 2

    if course_term == "fall":
        return max(0, min(overall_slack, fall_slack))
    if course_term == "spring":
        return max(0, min(overall_slack, spring_slack))
    return max(0, min(overall_slack, fall_slack, spring_slack))


def _get_sub_wants(courses: list[dict], want_codes: set[str], want_department: str | None) -> set[str]:
    # finds all prerequisite subjects needed to unlock wanted electives or an intended future department
    active_by_code = {c["code"]: c for c in courses if c.get("is_active", True)}
    to_visit = [code for code in want_codes if code in active_by_code]
    if want_department:
        # FUTURE: requires Student.preferred_department in DB + department tags on pre-specialization courses
        dept_codes = [c["code"] for c in active_by_code.values() if c.get("department") == want_department]
        to_visit.extend(dept_codes)
    sub_wants = set()
    direct_targets = set(to_visit)
    while to_visit:
        current_code = to_visit.pop()
        course = active_by_code[current_code]
        for and_group in course.get("prerequisite_groups", []):
            for req in and_group:
                if req in active_by_code and req not in direct_targets and req not in sub_wants:
                    sub_wants.add(req)
                    to_visit.append(req)
    return sub_wants


def _get_year_standard_codes(standard_plan: dict | None, current_level: int, department: str | None) -> set[str]:
    # FUTURE: returns standard guide courses for the student's level once STANDARD_PLAN is added to bylaw_data.py
    if not standard_plan:
        return set()
    year_entry = standard_plan.get(current_level) or standard_plan.get(str(current_level))
    if isinstance(year_entry, list):
        return set(year_entry)
    if isinstance(year_entry, dict):
        codes = set(year_entry.get("all") or year_entry.get("general") or [])
        if department:
            codes.update(year_entry.get(department) or [])
        return codes
    return set()


def _score_course(
    course: dict,
    course_slack: int,
    category_slack: int,
    depth: int,
    failed_codes: set[str],
    want_codes: set[str],
    avoid_codes: set[str],
    sub_want_codes: set[str],
    standard_codes: set[str] | None = None,
    unlocks_compulsory: bool = False,
    season_locked: bool = False,
) -> tuple:
    # assigns priority tuple: 0-slack bottlenecks first, then urgent/wanted/failed courses, avoided electives last
    code = course["code"]
    is_compulsory = course["requirement_type"] == "compulsory"
    is_failed = code in failed_codes
    comp_rank = 0 if unlocks_compulsory else 1
    effective_slack = course_slack if is_compulsory else min(course_slack, category_slack)

    if effective_slack == 0 and is_compulsory:
        return (0, 0, 0 if is_failed else 1, comp_rank, -depth, -course["credits"], code)
    if effective_slack == 0:
        pref_rank = 0 if code in want_codes else 1
        if code in avoid_codes:
            pref_rank = 2
        return (1, 0, pref_rank, comp_rank, -depth, -course["credits"], code)
    if not is_compulsory and code in avoid_codes:
        return (3, effective_slack, 2, comp_rank, -depth, -course["credits"], code)

    if code in want_codes:
        urgency = max(1, effective_slack - 1.5)
        sub_rank = 0
    elif is_failed or code in sub_want_codes:
        urgency = max(1, effective_slack - 1)
        sub_rank = 1
    else:
        urgency = effective_slack
        sub_rank = 2 if is_compulsory else 3 - (0.5 if standard_codes and code in standard_codes else 0)

    return (2, urgency, sub_rank, comp_rank, -depth, -course["credits"], code)


def _level_from_hours(earned_hours: int, level_thresholds: dict, slack_hours: int) -> int:
    # determines academic level from earned hours minus any configured level slack tolerance
    parsed = sorted(((int(lvl), int(mins)) for lvl, mins in level_thresholds.items()), reverse=True)
    for level, min_hours in parsed:
        if earned_hours >= max(0, min_hours - slack_hours):
            return level
    return parsed[-1][0]


def _pack_semester(
    eligible_courses: list[dict],
    chosen_codes: list[str],
    remaining_courses: list[dict],
    score_fn: Callable[[dict, list[dict], dict[str, int]], tuple],
    max_credits: int,
    max_courses: int,
    elective_hours_left: dict[str, int],
    strict_chosen: bool = False,
) -> list[dict]:
    # packs chosen courses first, then fills remaining slots one at a time using live priority scores
    eligible_by_code = {c["code"]: c for c in eligible_courses}
    chosen = []
    used_credits = 0

    for code in chosen_codes:
        course = eligible_by_code.get(code)
        if not course or used_credits + course["credits"] > max_credits or len(chosen) >= max_courses:
            continue
        chosen.append(course)
        used_credits += course["credits"]
        if course["requirement_type"] == "elective":
            group = course["requirement_group"]
            elective_hours_left[group] = max(0, elective_hours_left.get(group, 0) - course["credits"])

    # FUTURE: used when strict_chosen=True in What-If simulation mode to lock only user-selected courses
    if strict_chosen:
        return chosen

    picked_codes = {c["code"] for c in chosen}
    pool = [c for c in eligible_courses if c["code"] not in picked_codes]
    while pool and len(chosen) < max_courses:
        avail = [
            c for c in pool
            if used_credits + c["credits"] <= max_credits
            and (c["requirement_type"] != "elective" or elective_hours_left.get(c["requirement_group"], 0) > 0)
        ]
        if not avail:
            break
        remaining_now = [c for c in remaining_courses if c["code"] not in picked_codes]
        best = min(avail, key=lambda c: score_fn(c, remaining_now, elective_hours_left))
        chosen.append(best)
        picked_codes.add(best["code"])
        pool.remove(best)
        used_credits += best["credits"]
        if best["requirement_type"] == "elective":
            group = best["requirement_group"]
            elective_hours_left[group] = max(0, elective_hours_left.get(group, 0) - best["credits"])
    return chosen

def _credits_cap_for_gpa(gpa: float | None, normal_cap: int, prob_threshold: float, prob_max_credits: int) -> int:
    # returns the probation credit cap when CGPA is below threshold, otherwise the normal cap from settings
    if gpa is None or gpa >= prob_threshold:
        return normal_cap
    return prob_max_credits


def _build_course_reason(
    course: dict,
    effective_slack: int,
    is_failed: bool,
    want_codes: set[str],
    avoid_codes: set[str],
    sub_want_codes: set[str],
) -> str:
    # builds a short reason label explaining why this course was scheduled in this semester
    code = course["code"]
    if effective_slack == 0 and is_failed:
        return "Critical bottleneck (0 slack) & failed attempt retake"
    if effective_slack == 0:
        return "Critical bottleneck (0 slack)"
    if is_failed:
        return "Failed attempt retake"
    if code in want_codes:
        return "Preferred elective (Want)"
    if code in sub_want_codes:
        return "Prerequisite for preferred elective / target track"
    if code in avoid_codes:
        return "Fallback elective (Avoid)"
    if course["requirement_type"] == "elective":
        return "Elective requirement"
    return "Compulsory requirement"


def _simulate_plan(inputs: dict[str, Any], use_preferences: bool = True, ignore_chosen: bool = False) -> dict[str, Any]:
    # simulates term-by-term course scheduling until all compulsory and elective hours are satisfied
    student = _require(inputs, "student")
    settings = _require(inputs, "settings")
    starting_term = _require(inputs, "starting_term")
    courses = _require(inputs, "courses")

    # read every policy rule strictly from injected settings so no bylaw numbers live in the engine
    normal_cap = int(_require(settings, "default_credit_cap", "setting"))
    prob_threshold = float(_require(settings, "probation_gpa_threshold", "setting"))
    prob_max_credits = int(_require(settings, "probation_max_credits", "setting"))
    configured_max_courses = int(_require(settings, "max_courses_per_semester", "setting"))
    overload_max_courses = int(_require(settings, "overload_max_courses", "setting"))
    # FUTURE: senior_graduation_max_credits & 2-credit overload rule need SystemSetting rows / faculty confirmation
    senior_cap = int(_require(settings, "senior_graduation_max_credits", "setting"))
    senior_min_level = int(_require(settings, "senior_min_level", "setting"))
    two_credit_cap = int(_require(settings, "two_credit_overload_cap", "setting"))
    light_course_credits = int(_require(settings, "light_course_credits", "setting"))
    standard_course_credits = int(_require(settings, "standard_course_credits", "setting"))
    benchmark_terms = int(_require(settings, "graduation_benchmark_terms", "setting"))
    level_thresholds = _require(settings, "level_thresholds", "setting")
    # FUTURE: level_slack_hours requires a SystemSetting row if the faculty allows level credit tolerance
    level_slack = int(_require(settings, "level_slack_hours", "setting"))
    # FUTURE: simulated_pass_gpa requires a SystemSetting row if admins should tune probation recovery assumptions
    pass_gpa = float(_require(settings, "simulated_pass_gpa", "setting"))
    max_simulation_terms = int(_require(settings, "max_simulation_terms", "setting"))

    has_department = bool(_require(student, "has_department", "student field"))
    can_take_7th = bool(_require(student, "can_take_7th_course", "student field"))
    sim_gpa = student["cgpa"]  # required key, value may be None for new students

    course_map, unlocks_map = _build_graph(courses, has_department)
    memo = {}

    passed = set(_require(inputs, "passed_course_codes"))
    in_progress = set(_require(inputs, "in_progress_course_codes"))
    satisfied = passed | in_progress
    failed = set(_require(inputs, "failed_course_codes")) - satisfied
    electives_left = dict(_require(inputs, "elective_hours_remaining"))
    if not has_department and "department" in electives_left:
        electives_left["department"] = 0

    # account for in-progress courses toward earned hours and remaining elective caps (assumed passing)
    earned_hours = int(_require(student, "earned_hours", "student field"))
    for code in in_progress - passed:
        if code in course_map:
            earned_hours += course_map[code]["credits"]
            if course_map[code]["requirement_type"] == "elective":
                grp = course_map[code]["requirement_group"]
                electives_left[grp] = max(0, electives_left.get(grp, 0) - course_map[code]["credits"])

    current_level = max(
        int(_require(student, "academic_level", "student field")),
        _level_from_hours(earned_hours, level_thresholds, level_slack),
    )

    prefs = inputs.get("preferences", {}) if use_preferences else {}
    want_codes = set(prefs.get("want", []))
    avoid_codes = set(prefs.get("avoid", []))
    # FUTURE: want_department requires Student.preferred_department in DB
    sub_want_codes = _get_sub_wants(courses, want_codes, prefs.get("want_department"))

    # FUTURE: standard_plan requires STANDARD_PLAN in bylaw_data.py (or recommended_level on Course)
    standard_plan = inputs.get("standard_plan")

    # FUTURE: chosen_codes & strict_chosen require a What-If simulation request payload in tree_views.py
    chosen_codes = [] if ignore_chosen else list(inputs.get("chosen_codes", []))
    strict_chosen = False if ignore_chosen else bool(inputs.get("strict_chosen", False))

    cur_year = int(_require(starting_term, "academic_year", "starting_term field"))
    term_type = _require(starting_term, "term", "starting_term field")
    is_summer = term_type == "summer"
    if is_summer:
        cur_year, term_type = _next_term(cur_year, term_type)

    completed_terms = int(_require(starting_term, "completed_terms_count", "starting_term field"))
    # if in_progress courses exist in a regular term, that term is occupied so planning starts next term
    if in_progress and not is_summer:
        cur_year, term_type = _next_term(cur_year, term_type)
        occupied_terms = completed_terms + 1
    else:
        occupied_terms = completed_terms

    terms_budget = max(0, benchmark_terms - occupied_terms)
    term_number = occupied_terms

    semesters = []
    warnings = []

    while len(semesters) < max_simulation_terms:
        remaining = [c for c in course_map.values() if c["code"] not in satisfied]
        if not any(c["requirement_type"] == "compulsory" for c in remaining) and all(h <= 0 for h in electives_left.values()):
            break

        eligible = [
            c for c in remaining
            if _is_course_eligible(c, satisfied, current_level, earned_hours, term_type, electives_left)
        ]
        if not eligible:
            other_term = "spring" if term_type == "fall" else "fall"
            if not any(_is_course_eligible(c, satisfied, current_level, earned_hours, other_term, electives_left) for c in remaining):
                warnings.append({
                    "code": "catalog_blocked",
                    "severity": "error",
                    "message": "Remaining requirements cannot be unlocked with active catalog courses.",
                    "message_ar": "لا يمكن فتح المتطلبات المتبقية بالمواد المتاحة حالياً في اللائحة.",
                })
                break

        student_dept = student.get("department") if has_department else None
        level_standard = _get_year_standard_codes(standard_plan, current_level, student_dept)
        other_term = "spring" if term_type == "fall" else "fall"
        min_terms_now = _estimate_min_terms_left(
            remaining, course_map, unlocks_map, satisfied, electives_left,
            term_type, earned_hours, current_level, level_thresholds, level_slack, normal_cap,
        )
        eff_budget = max(terms_budget, min_terms_now)
        last_term = term_type if eff_budget % 2 == 1 else other_term

        eff_slack_by_code = {}

        def _score_live(c: dict, rem_now: list[dict], elec_left_now: dict[str, int]) -> tuple:
            c_code = c["code"]
            rem_codes_now = {r["code"] for r in rem_now}
            sat_now = satisfied | (set(course_map) - rem_codes_now)
            live_memo = {}
            c_slack = _get_course_slack(
                c_code, unlocks_map, course_map, live_memo, eff_budget, last_term,
                rem_codes_now, sat_now, elec_left_now,
            )
            depth = _get_chain_depth(
                c_code, unlocks_map, course_map, live_memo, last_term,
                rem_codes_now, sat_now, elec_left_now,
            )
            cat_slack = _get_category_slack(
                c["requirement_group"],
                elec_left_now.get(c["requirement_group"], 0),
                rem_now,
                term_type,
                eff_budget,
                c["typical_term"],
            )
            eff_slack_by_code[c_code] = c_slack if c["requirement_type"] == "compulsory" else min(c_slack, cat_slack)
            unlocks_comp = any(
                ch in rem_codes_now
                and course_map[ch]["requirement_type"] == "compulsory"
                and not _prereqs_met(course_map[ch], sat_now)
                for ch in unlocks_map.get(c_code, ())
            )
            return _score_course(
                c, c_slack, cat_slack, depth, failed, want_codes, avoid_codes, sub_want_codes,
                level_standard, unlocks_comp, c["typical_term"] == term_type,
            )
        
        term_index = len(semesters)
        is_good_standing = sim_gpa is None or sim_gpa >= prob_threshold

        # FUTURE: student["max_credits_per_term"] requires a custom student credit-cap field or What-If parameter
        base_cap = _credits_cap_for_gpa(sim_gpa, normal_cap, prob_threshold, prob_max_credits)
        total_hours_left = (
            sum(c["credits"] for c in remaining if c["requirement_type"] == "compulsory")
            + sum(electives_left.values())
        )
        is_grad_senior = current_level >= senior_min_level and total_hours_left <= senior_cap
        min_terms_at_max = _estimate_min_terms_left(
            remaining, course_map, unlocks_map, satisfied, electives_left,
            term_type, earned_hours, current_level, level_thresholds, level_slack, senior_cap,
        )
        has_light_overload = (
            any(c["credits"] == light_course_credits for c in eligible)
            and total_hours_left > terms_budget * normal_cap
            and min_terms_at_max <= terms_budget
        )

        # FUTURE: senior graduation overload & 2-credit 7-course rule need bylaw confirmation from faculty
        overload_cap = None
        if is_good_standing and (can_take_7th or is_grad_senior):
            overload_cap = senior_cap
        elif is_good_standing and has_light_overload:
            overload_cap = two_credit_cap

        max_credits = max(base_cap, overload_cap) if overload_cap is not None else base_cap

        # FUTURE: student["max_credits_per_term"] requires a custom student credit-cap field or What-If parameter
        custom_cap = student.get("max_credits_per_term") if term_index == 0 else None
        if custom_cap is not None:
            max_credits = min(max_credits, int(custom_cap))

        allow_7th = overload_cap is not None and max_credits >= two_credit_cap
        max_courses = overload_max_courses if allow_7th else configured_max_courses
        if max_credits < normal_cap:
            max_courses = min(max_courses, max_credits // standard_course_credits)

        term_chosen = chosen_codes if term_index == 0 else []
        if term_index == 0 and earned_hours == 0 and completed_terms == 0 and not term_chosen and level_standard:
            term_chosen = [c["code"] for c in eligible if c["code"] in level_standard]

        for c in eligible:
            if c["code"] in term_chosen:
                _score_live(c, remaining, electives_left)

        picked = _pack_semester(
            eligible,
            term_chosen,
            remaining,
            _score_live,
            max_credits,
            max_courses,
            electives_left,
            strict_chosen if term_index == 0 else False,
        )

        if eligible and not picked and not (strict_chosen and term_index == 0):
            warnings.append({
                "code": "credit_limit_blocked",
                "severity": "error",
                "message": "Remaining courses exceed the semester credit limit.",
                "message_ar": "المواد المتبقية تتجاوز الحد الأقصى للساعات المعتمدة في الفصل.",
            })
            break

        term_number += 1
        term_credits = sum(c["credits"] for c in picked)
        comp_credits = sum(c["credits"] for c in picked if c["requirement_type"] == "compulsory")
        elec_credits = sum(c["credits"] for c in picked if c["requirement_type"] == "elective")

        sem_courses = []
        for c in picked:
            code = c["code"]
            pref_val = "want" if code in want_codes else ("avoid" if code in avoid_codes else "none")
            sem_courses.append({
                "code": code,
                "name": c.get("name", code),
                "name_ar": c.get("name_ar", ""),
                "credits": c["credits"],
                "typical_term": c["typical_term"],
                "category": c["requirement_type"],
                "requirement_group": c["requirement_group"],
                "preference": pref_val,
                "is_retake": code in failed,
                "slack": eff_slack_by_code.get(code, 0),
                "reason": _build_course_reason(
                    c, eff_slack_by_code.get(code, 0), code in failed, want_codes, avoid_codes, sub_want_codes
                ),
            })

        satisfied.update(c["code"] for c in picked)
        failed -= {c["code"] for c in picked}

        # updates simulated CGPA using simulated_pass_gpa so probation students exit probation accurately
        if sim_gpa is not None and term_credits > 0:
            sim_gpa = ((sim_gpa * earned_hours) + (pass_gpa * term_credits)) / (earned_hours + term_credits)

        earned_hours += term_credits
        current_level = max(
            current_level,
            _level_from_hours(earned_hours, level_thresholds, level_slack),
        )

        semesters.append({
            "term_index": term_number,
            "label": _term_label(cur_year, term_type),
            "term_type": term_type,
            "credit_cap": max_credits,
            "total_credits": term_credits,
            "compulsory_credits": comp_credits,
            "elective_credits": elec_credits,
            "level_after": current_level,
            "courses": sem_courses,
        })
        cur_year, term_type = _next_term(cur_year, term_type)
        terms_budget = max(0, terms_budget - 1)

    graduated = (
        not any(c["requirement_type"] == "compulsory" for c in course_map.values() if c["code"] not in satisfied)
        and all(h <= 0 for h in electives_left.values())
    )
    remaining_hours = sum(sem["total_credits"] for sem in semesters)
    projected_term = semesters[-1]["label"] if semesters else _term_label(cur_year, term_type)
    total_terms = semesters[-1]["term_index"] if semesters else occupied_terms

    if total_terms > benchmark_terms:
        warnings.append({
            "code": "exceeds_8_terms",
            "severity": "info",
            "message": f"Your path takes {total_terms} terms. Taking summer courses or a 7th course can help you graduate on time.",
            "message_ar": f"مسارك الحالي يستغرق {total_terms} فصول. التسجيل في الصيفي أو مادة سابعة يساعدك على التخرج في موعدك.",
            "suggestions": {
                "can_take_7th_course": can_take_7th,
                "summer_recommended": True,
            },
        })

    return {
        "remaining_hours": remaining_hours,
        "estimated_semesters": len(semesters),
        "projected_graduation_term": projected_term,
        "is_on_track_with_peers": total_terms <= benchmark_terms,
        "graduated": graduated,
        "warnings": warnings,
        "semesters": semesters,
    }


def calculate_slack_cpm_path(inputs: dict[str, Any]) -> dict[str, Any]:
    # main entry point: runs baseline vs preferred paths to detect preference or course-selection delays
    baseline = _simulate_plan(inputs, use_preferences=False, ignore_chosen=True)
    preferred = _simulate_plan(inputs, use_preferences=True, ignore_chosen=False)

    baseline_sems = baseline["estimated_semesters"]
    preferred_sems = preferred["estimated_semesters"]
    warnings = list(preferred["warnings"])

    if preferred_sems > baseline_sems:
        prefs = inputs.get("preferences", {})
        want_list = prefs.get("want", [])
        avoid_list = prefs.get("avoid", [])
        chosen_list = inputs.get("chosen_codes", [])
        caused_by = list(dict.fromkeys(avoid_list + want_list + chosen_list))
        diff = preferred_sems - baseline_sems
        if caused_by:
            warnings.insert(0, {
                "code": "preference_delay",
                "severity": "warning",
                "message": f"Your selections ({', '.join(caused_by)}) push your graduation back by {diff} semester(s).",
                "message_ar": f"اختياراتك ({'، '.join(caused_by)}) تؤخر تخرجك بمقدار {diff} فصل دراسي.",
                "caused_by": caused_by,
            })

    return {
        "remaining_hours": preferred["remaining_hours"],
        "baseline_semesters": baseline_sems,
        "estimated_semesters": preferred_sems,
        "projected_graduation_term": preferred["projected_graduation_term"],
        "is_on_track_with_peers": preferred["is_on_track_with_peers"],
        "graduated": preferred["graduated"],
        "warnings": warnings,
        "semesters": preferred["semesters"],
    }
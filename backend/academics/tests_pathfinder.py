from django.test import SimpleTestCase
from academics.pathfinder import calculate_slack_cpm_path

BASE_SETTINGS = {
    "default_credit_cap": 18, "probation_gpa_threshold": 2.0, "probation_max_credits": 12,
    "max_courses_per_semester": 6, "overload_max_courses": 7, "senior_graduation_max_credits": 21,
    "senior_min_level": 4, "two_credit_overload_cap": 20, "light_course_credits": 2,
    "standard_course_credits": 3, "graduation_benchmark_terms": 8,
    "level_thresholds": {1: 0, 2: 36, 3: 72, 4: 108},
    "level_slack_hours": 0, "simulated_pass_gpa": 2.5, "max_simulation_terms": 16,
}

def _build_payload(catalog, student, start_term, settings, preferences, chosen_codes, strict_chosen, standard_plan):
    prefs = preferences or {}
    return {
        "courses": catalog,
        "student": {**student, "cgpa": student["gpa"], "can_take_7th_course": False},
        "starting_term": {"academic_year": 2026, "term": start_term["term_type"], "completed_terms_count": start_term["completed_terms_count"]},
        "settings": settings, "elective_hours_remaining": student["elective_hours_remaining"],
        "passed_course_codes": student["passed_codes"], "in_progress_course_codes": student.get("in_progress_codes", []),
        "failed_course_codes": student.get("failed_codes", []),
        "preferences": {"want": prefs.get("want_codes", []), "avoid": prefs.get("avoid_codes", [])},
        "chosen_codes": chosen_codes or [], "strict_chosen": strict_chosen, "standard_plan": standard_plan,
    }
    
def generate_graduation_plan(catalog, student, start_term, settings, preferences=None, chosen_codes=None, strict_chosen=False, standard_plan=None):
    payload = _build_payload(catalog, student, start_term, settings, preferences, chosen_codes, strict_chosen, standard_plan)
    res = calculate_slack_cpm_path(payload)
    first_idx = res["semesters"][0]["term_index"] if res["semesters"] else 0
    sems = [{"term_index": s["term_index"] - first_idx, "term_type": s["term_type"], "level_after": s["level_after"], "credits": s["total_credits"], "courses": [c["code"] for c in s["courses"]]} for s in res["semesters"]]
    return {
        **res, "semesters": sems, "total_terms": res["estimated_semesters"],
        "is_delayed": not res["is_on_track_with_peers"], "delay_terms": res["estimated_semesters"] - res["baseline_semesters"],
    }

def make_course(code: str, credits: int = 3, req_type: str = "compulsory", req_group: str = "faculty", term: str = "both", prereqs: list[list[str]] | None = None, min_level: int = 1, min_hours: int = 0) -> dict:
    return {"code": code, "credits": credits, "requirement_type": req_type, "requirement_group": req_group, "typical_term": term, "prerequisite_groups": prereqs or [], "min_level": min_level, "min_earned_hours": min_hours, "is_active": True}

GENERAL_AND_FACULTY = [
    ("HU111", 2, "compulsory", "general", "fall", [], 1, 0), ("HU112", 2, "compulsory", "general", "spring", [["HU111"]], 1, 0), ("HU313", 2, "compulsory", "general", "fall", [], 1, 0),
    ("HU334", 3, "elective", "general", "both", [], 1, 0), ("HU323", 3, "elective", "general", "both", [], 1, 0),
    ("CS111", 3, "compulsory", "faculty", "fall", [], 1, 0), ("MA111", 3, "compulsory", "faculty", "fall", [], 1, 0), ("ST121", 3, "compulsory", "faculty", "fall", [], 1, 0), ("PH111", 3, "compulsory", "faculty", "fall", [], 1, 0), ("IS231", 3, "compulsory", "faculty", "fall", [], 1, 0),
    ("CS112", 3, "compulsory", "faculty", "spring", [["CS111"]], 1, 0), ("MA112", 3, "compulsory", "faculty", "spring", [["MA111"]], 1, 0), ("MA113", 3, "compulsory", "faculty", "spring", [["MA111"]], 1, 0), ("ST122", 3, "compulsory", "faculty", "spring", [["ST121"]], 1, 0), ("IT111", 3, "compulsory", "faculty", "spring", [["PH111"]], 1, 0),
    ("CS213", 3, "compulsory", "faculty", "fall", [["CS112"]], 1, 0), ("CS214", 3, "compulsory", "faculty", "fall", [["CS112"]], 1, 0), ("CS221", 3, "compulsory", "faculty", "fall", [["IT111"]], 1, 0), ("IT221", 3, "compulsory", "faculty", "fall", [["IT111"]], 1, 0), ("IS211", 3, "compulsory", "faculty", "fall", [["CS112"]], 1, 0),
    ("CS241", 3, "compulsory", "faculty", "spring", [["CS214"]], 1, 0), ("CS251", 3, "compulsory", "faculty", "spring", [["CS213"]], 1, 0), ("IT222", 3, "compulsory", "faculty", "spring", [["IT221"]], 1, 0), ("IT223", 3, "compulsory", "faculty", "spring", [["CS112"]], 1, 0), ("IS351", 3, "compulsory", "faculty", "fall", [["IS231"]], 1, 0), ("CS316", 3, "compulsory", "faculty", "spring", [["CS214"]], 1, 0),
    ("IS240", 3, "elective", "faculty", "spring", [["MA113"]], 1, 0), ("IT241", 3, "elective", "faculty", "spring", [["MA113"]], 1, 0), ("CS313", 3, "elective", "faculty", "fall", [["CS213"]], 1, 0), ("CS322", 3, "elective", "faculty", "fall", [["CS221"]], 1, 0), ("CS371", 3, "elective", "faculty", "fall", [["CS214"]], 1, 0),
]

DEPARTMENT_COURSES = [
    ("IS312", 3, "compulsory", "department", "fall", [["IS211"]], 2, 60), ("IS350", 3, "compulsory", "department", "fall", [["IS211"]], 2, 60), ("IS360", 3, "compulsory", "department", "fall", [["IS211"]], 2, 60), ("IS365", 3, "compulsory", "department", "fall", [["IS211"]], 2, 60), ("IS414", 3, "compulsory", "department", "fall", [["IS211"]], 2, 60), ("GP1", 3, "compulsory", "department", "fall", [], 4, 0),
    ("IS313", 3, "compulsory", "department", "spring", [["IS312"]], 2, 60), ("IS333", 3, "compulsory", "department", "spring", [["IS231"]], 2, 60), ("IS345", 3, "compulsory", "department", "spring", [["IT223"]], 2, 60), ("IS352", 3, "compulsory", "department", "spring", [["IS351"]], 2, 60), ("IS448", 3, "compulsory", "department", "spring", [["IS312"]], 2, 60), ("IS451", 3, "compulsory", "department", "spring", [["IS351"]], 2, 60), ("GP2", 3, "compulsory", "department", "spring", [["GP1"]], 4, 0),
    ("IT322", 3, "elective", "department", "fall", [["IT222"]], 2, 60), ("IS421", 3, "elective", "department", "fall", [["IS312"]], 2, 60), ("IS434", 3, "elective", "department", "fall", [["IS352"]], 2, 60),
    ("IS321", 3, "elective", "department", "spring", [["CS251"]], 2, 60), ("IS422", 3, "elective", "department", "spring", [["IS312"]], 2, 60), ("IS435", 3, "elective", "department", "spring", [["IS313"]], 2, 60), ("CS352", 3, "elective", "department", "spring", [["CS251"]], 2, 60), ("CS460", 3, "elective", "department", "spring", [["CS241"]], 2, 60),
]

STANDARD_IS_CATALOG = [make_course(*row) for row in GENERAL_AND_FACULTY + DEPARTMENT_COURSES]
assert sum(c["credits"] for c in STANDARD_IS_CATALOG if c["requirement_type"] == "compulsory") == 108

STANDARD_PLAN = {
    1: ["HU111", "CS111", "MA111", "PH111", "IS231", "ST121", "ST122", "IT111", "MA112", "MA113", "CS112", "HU112"],
    2: ["IS211", "CS213", "CS214", "IT221", "CS221", "CS241", "CS251", "IT222", "IT223", "IS240", "IT241"],
    3: {"all": ["IS351", "CS316", "HU313"], "IS": ["IS312", "IS350", "IS360", "IS365", "IS313", "IS333", "IS345", "IS352"]},
    4: {"all": [], "IS": ["GP1", "GP2", "IS414", "IS448", "IS451"]},
}
SEM1_STD, SEM2_STD = ["HU111", "CS111", "MA111", "PH111", "IS231", "ST121"], ["ST122", "IT111", "MA112", "MA113", "CS112", "HU112"]

def _print_plan(label: str, plan: dict, start_sem: int = 1):
    print(f"\n=== {label} (graduated={plan['graduated']}, terms={plan['total_terms']}) ===")
    for sem in plan["semesters"]:
        print(f"Sem {sem['term_index'] + start_sem} ({sem['term_type']:6s}) | Lvl {sem['level_after']} | {sem['credits']}h | {sem['courses']}")


def test_student_1_very_normal():
    student_1 = {"passed_codes": [], "earned_hours": 0, "academic_level": 1, "gpa": None, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 6, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_1, {"term_type": "fall", "completed_terms_count": 0}, BASE_SETTINGS, standard_plan=STANDARD_PLAN)
    for sem in plan["semesters"]:
        print(f"Sem {sem['term_index'] + 1} ({sem['term_type']:6s}) | Lvl {sem['level_after']} | {sem['credits']}h | {sem['courses']}")
    assert plan["graduated"] and plan["total_terms"] == 8 and sum(s["credits"] for s in plan["semesters"]) == 144 and not plan["is_delayed"]
    assert set(plan["semesters"][0]["courses"]) == set(SEM1_STD)

def test_student_2_skipped_semester():
    student_2 = {"passed_codes": SEM1_STD, "earned_hours": 17, "academic_level": 1, "gpa": 3.10, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 6, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_2, {"term_type": "fall", "completed_terms_count": 1}, BASE_SETTINGS, standard_plan=STANDARD_PLAN)
    assert plan["graduated"] and 17 + sum(s["credits"] for s in plan["semesters"]) == 144 and plan["total_terms"] >= 8 and len(plan["semesters"][0]["courses"]) == 4
    
def test_student_3_off_path_warning():
    passed_y2 = SEM1_STD + SEM2_STD + ["IS211", "CS213", "CS214", "IT221", "CS221", "HU334", "HU323", "IS240", "IT241", "CS241", "CS251", "IT222", "IT223"]
    student_3 = {"passed_codes": passed_y2, "earned_hours": 73, "academic_level": 3, "gpa": 2.85, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 0, "faculty": 3, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_3, {"term_type": "fall", "completed_terms_count": 4}, BASE_SETTINGS, chosen_codes=["CS313", "IT322"], strict_chosen=True, standard_plan=STANDARD_PLAN)
    assert plan["is_delayed"] is True and plan["delay_terms"] >= 2 and len(plan["warnings"]) > 0

def test_student_4_probation_recovery():
    student_4 = {"passed_codes": SEM1_STD + SEM2_STD, "earned_hours": 34, "academic_level": 1, "gpa": 1.75, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 6, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_4, {"term_type": "fall", "completed_terms_count": 2}, BASE_SETTINGS, standard_plan=STANDARD_PLAN)
    assert plan["graduated"] and 34 + sum(s["credits"] for s in plan["semesters"]) == 144 and plan["semesters"][0]["credits"] <= 12 and any(s["credits"] > 12 for s in plan["semesters"][1:])

def test_student_5_heavy_failures_probation():
    passed, failed = SEM1_STD + ["CS112", "MA112", "IT111", "HU112"], ["MA113", "ST122", "CS213", "CS214", "IS211", "HU334"]
    student_5 = {"passed_codes": passed, "failed_codes": failed, "earned_hours": 28, "academic_level": 1, "gpa": 1.65, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 6, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_5, {"term_type": "spring", "completed_terms_count": 3}, BASE_SETTINGS, standard_plan=STANDARD_PLAN)
    assert plan["graduated"] and 28 + sum(s["credits"] for s in plan["semesters"]) == 144 and plan["semesters"][0]["credits"] <= 12 and {"MA113", "ST122"}.issubset(set(plan["semesters"][0]["courses"]))

def test_student_6_minor_failures_on_time():
    passed = SEM1_STD + ["CS112", "IT111", "MA113", "MA112", "HU112", "HU323", "HU334"]
    student_6 = {"passed_codes": passed, "failed_codes": ["ST122"], "earned_hours": 37, "academic_level": 2, "gpa": 2.45, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 0, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_6, {"term_type": "fall", "completed_terms_count": 2}, BASE_SETTINGS, standard_plan=STANDARD_PLAN)
    assert plan["graduated"] and plan["total_terms"] == 6 and 37 + sum(s["credits"] for s in plan["semesters"]) == 144 and not plan["is_delayed"], plan

def test_student_7_transfer_student():
    by_code = {c["code"]: c for c in STANDARD_IS_CATALOG}
    passed = ["CS111", "CS112", "CS213", "IS211", "MA111", "MA112", "MA113", "IS240", "IS231", "IS351", "HU111", "HU334"]
    assert all(not by_code[c]["prerequisite_groups"] or any(all(r in passed for r in g) for g in by_code[c]["prerequisite_groups"]) for c in passed)
    student_7 = {"passed_codes": passed, "earned_hours": 35, "academic_level": 1, "gpa": 3.05, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 3, "faculty": 6, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_7, {"term_type": "fall", "completed_terms_count": 2}, BASE_SETTINGS, standard_plan=STANDARD_PLAN)
    _print_plan("Student 7: Transfer Year 2 (35h credited)", plan, start_sem=3)
    assert plan["graduated"] and plan["total_terms"] == 6 and 35 + sum(s["credits"] for s in plan["semesters"]) == 144 and not plan["is_delayed"]
    
def test_student_8_in_progress_undeclared_prefs():
    passed = SEM1_STD + SEM2_STD + ["IS211", "CS213", "CS214", "IT221", "CS221", "HU334"]
    in_prog = ["IS240", "IT241", "CS241", "CS251", "IT222", "IT223"]
    student_8 = {"passed_codes": passed, "in_progress_codes": in_prog, "earned_hours": 52, "academic_level": 2, "gpa": 2.90, "has_department": False, "elective_hours_remaining": {"general": 3, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_8, {"term_type": "fall", "completed_terms_count": 4}, BASE_SETTINGS, preferences={"want_codes": ["CS322"], "avoid_codes": ["CS313", "CS371"]}, standard_plan=STANDARD_PLAN)
    assert plan["graduated"] and not plan["warnings"]
    assert plan["semesters"][0]["term_type"] == "spring" and "CS316" in plan["semesters"][0]["courses"]
    assert "CS322" in plan["semesters"][1]["courses"]

def test_student_9_deep_transfer_student():
    by_code = {c["code"]: c for c in STANDARD_IS_CATALOG}
    passed = ["HU111", "HU112", "CS111", "CS112", "MA111", "MA112", "MA113", "IS231", "IS211", "CS213", "CS214", "IS351", "HU334"]
    assert all(not by_code[c]["prerequisite_groups"] or any(all(r in passed for r in g) for g in by_code[c]["prerequisite_groups"]) for c in passed)
    student_9 = {"passed_codes": passed, "earned_hours": 37, "academic_level": 2, "gpa": 3.15, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 3, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_9, {"term_type": "fall", "completed_terms_count": 2}, BASE_SETTINGS, standard_plan=STANDARD_PLAN)
    assert plan["graduated"] and plan["total_terms"] == 6 and 37 + sum(s["credits"] for s in plan["semesters"]) == 144 and not plan["is_delayed"]

def test_student_10_want_and_avoid_electives():
    y2_courses = ["IS211", "CS213", "CS214", "IT221", "CS221", "CS241", "CS251", "IT222", "IT223", "IS240", "IT241", "HU334"]
    student_10 = {"passed_codes": SEM1_STD + SEM2_STD + y2_courses, "earned_hours": 70, "academic_level": 2, "gpa": 3.20, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 3, "faculty": 3, "department": 21}}
    prefs = {"want_codes": ["CS322", "IS434"], "avoid_codes": ["CS313", "CS371", "IS435"]}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_10, {"term_type": "fall", "completed_terms_count": 4}, BASE_SETTINGS, preferences=prefs, standard_plan=STANDARD_PLAN)
    _print_plan("Student 10: Want & Avoid Electives (70h credited)", plan, start_sem=5)
    picked = [c for s in plan["semesters"] for c in s["courses"]]
    assert plan["graduated"] and plan["total_terms"] == 4 and 70 + sum(s["credits"] for s in plan["semesters"]) == 144 and "CS322" in picked and "IS434" in picked and not any(c in picked for c in prefs["avoid_codes"])

def test_student_11_strict_chosen_delay_warning():
    student_11 = {"passed_codes": SEM1_STD + SEM2_STD, "earned_hours": 34, "academic_level": 1, "gpa": 3.00, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 6, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_11, {"term_type": "fall", "completed_terms_count": 2}, BASE_SETTINGS, chosen_codes=["HU323", "HU334"], strict_chosen=True, standard_plan=STANDARD_PLAN)
    _print_plan("Student 11: Strict Chosen Electives -> Delay Detection", plan, start_sem=3)
    assert plan["graduated"] and plan["is_delayed"] and plan["delay_terms"] == 2 and plan["warnings"]

def test_student_12_level_slack_and_senior_21h():
    y2_courses = ["IS211", "CS213", "CS214", "IT221", "CS221", "CS241", "CS251", "IT222", "IT223", "IS240", "IT241", "HU334"]
    y3_courses = ["IS351", "HU313", "IS312", "IS350", "IS360", "IS365", "IT322", "IS313", "IS352", "CS352", "CS460", "IS321"]
    student_12 = {"passed_codes": SEM1_STD + SEM2_STD + y2_courses + y3_courses, "earned_hours": 105, "academic_level": 3, "gpa": 2.85, "has_department": True, "department": "IS", "elective_hours_remaining": {"general": 3, "faculty": 3, "department": 9}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_12, {"term_type": "fall", "completed_terms_count": 6}, {**BASE_SETTINGS, "level_slack_hours": 3}, standard_plan=STANDARD_PLAN)
    _print_plan("Student 12: Level Slack 3h + Senior 21h/7-Course Rule (105h)", plan, start_sem=7)
    assert plan["graduated"] and plan["total_terms"] == 2 and plan["semesters"][1]["credits"] == 21 and len(plan["semesters"][1]["courses"]) == 7 and 105 + sum(s["credits"] for s in plan["semesters"]) == 144

def test_student_13_nonstrict_chosen_and_custom_cap():
    student_13 = {"passed_codes": SEM1_STD + SEM2_STD, "earned_hours": 34, "academic_level": 1, "gpa": 3.10, "has_department": False, "max_credits_per_term": 15, "elective_hours_remaining": {"general": 6, "faculty": 9, "department": 21}}
    plan = generate_graduation_plan(STANDARD_IS_CATALOG, student_13, {"term_type": "fall", "completed_terms_count": 2}, BASE_SETTINGS, preferences={"want_codes": ["IS312"]}, chosen_codes=["HU323"], strict_chosen=False, standard_plan=STANDARD_PLAN)
    _print_plan("Student 13: Non-Strict Chosen + 15h Cap + Sub-Want Boost", plan, start_sem=3)
    assert plan["semesters"][0]["credits"] == 15 and "HU323" in plan["semesters"][0]["courses"] and "IS211" in plan["semesters"][0]["courses"]

if __name__ == "__main__":
    test_student_1_very_normal(); test_student_2_skipped_semester(); test_student_3_off_path_warning()
    test_student_4_probation_recovery(); test_student_5_heavy_failures_probation(); test_student_6_minor_failures_on_time()
    test_student_7_transfer_student(); test_student_8_in_progress_undeclared_prefs(); test_student_9_deep_transfer_student()
    print("Students 1-9 passed!")
    test_student_10_want_and_avoid_electives(); test_student_11_strict_chosen_delay_warning()
    test_student_12_level_slack_and_senior_21h(); test_student_13_nonstrict_chosen_and_custom_cap()
    print("\nAll 13 students passed!")
    
class PathfinderLegacyRegressionTests(SimpleTestCase):
    def test_all_13_students(self):
        for name, fn in list(globals().items()):
            if name.startswith("test_student_"):
                with self.subTest(case=name):
                    fn()
                    
                    
def _assert_plan_invariants(tc, plan, payload):
    courses = payload["courses"]
    by_code = {c["code"]: c for c in courses}
    se = payload["settings"]
    st = payload["student"]
    has_dept = bool(st["has_department"])
    passed = set(payload["passed_course_codes"])
    in_prog = set(payload["in_progress_course_codes"])
    sat = passed | in_prog
    elec_left = dict(payload["elective_hours_remaining"])
    if not has_dept and "department" in elec_left:
        elec_left["department"] = 0

    eh = int(st["earned_hours"])
    for code in in_prog - passed:
        c = by_code.get(code)
        if c and c.get("is_active", True) and (has_dept or c["requirement_group"] != "department"):
            eh += c["credits"]
            if c["requirement_type"] == "elective":
                grp = c["requirement_group"]
                elec_left[grp] = max(0, elec_left.get(grp, 0) - c["credits"])

    thresholds = sorted(
        ((int(k), int(v)) for k, v in se["level_thresholds"].items()),
        reverse=True,
    )

    def level_for(hours):
        for lvl, min_h in thresholds:
            if hours >= max(0, min_h - se["level_slack_hours"]):
                return lvl
        return 1

    cl = max(int(st["academic_level"]), level_for(eh))
    seen = set()

    tc.assertEqual(plan["estimated_semesters"], len(plan["semesters"]))
    tc.assertGreaterEqual(plan["baseline_semesters"], 0)

    for sem in plan["semesters"]:
        tt = sem["term_type"]
        codes = [c["code"] for c in sem["courses"]]
        tc.assertEqual(len(codes), len(set(codes)), f"Duplicate in term: {codes}")
        tc.assertLessEqual(len(codes), se["overload_max_courses"])
        term_credits = 0

        for code in codes:
            tc.assertIn(code, by_code)
            tc.assertNotIn(code, seen, f"Scheduled twice: {code}")
            tc.assertNotIn(code, passed, f"Already passed: {code}")
            tc.assertNotIn(code, in_prog, f"Already in progress: {code}")
            c = by_code[code]
            tc.assertTrue(c.get("is_active", True), f"Inactive scheduled: {code}")
            if not has_dept:
                tc.assertNotEqual(
                    c["requirement_group"], "department",
                    f"Department course for undeclared student: {code}",
                )
            if tt in ("fall", "spring"):
                tc.assertIn(c["typical_term"], (tt, "both"), f"Wrong term {tt} for {code}")
            elif tt == "summer":
                tc.assertEqual(c["typical_term"], "both", f"Non-both in summer: {code}")
            tc.assertGreaterEqual(cl, c["min_level"], f"Level {cl} < {c['min_level']} for {code}")
            tc.assertGreaterEqual(eh, c["min_earned_hours"], f"Hours {eh} < {c['min_earned_hours']} for {code}")
            groups = c.get("prerequisite_groups", [])
            tc.assertTrue(
                not groups or any(all(r in sat for r in g) for g in groups),
                f"Unmet prerequisites for {code}",
            )
            if c["requirement_type"] == "elective":
                grp = c["requirement_group"]
                tc.assertGreater(elec_left.get(grp, 0), 0, f"Over-scheduled elective {code} in {grp}")
                elec_left[grp] = max(0, elec_left.get(grp, 0) - c["credits"])
            term_credits += c["credits"]

        tc.assertEqual(term_credits, sem["total_credits"])
        cap = sem.get("credit_cap")
        if cap is not None:
            tc.assertLessEqual(term_credits, cap)
        seen.update(codes)
        sat.update(codes)
        eh += term_credits
        cl = max(cl, level_for(eh))

    if plan["graduated"]:
        req_comp = {
            c["code"] for c in courses
            if c.get("is_active", True) and c["requirement_type"] == "compulsory"
            and (has_dept or c["requirement_group"] != "department")
        }
        tc.assertLessEqual(req_comp, sat, f"Missing compulsory: {req_comp - sat}")
        for grp, rem_h in elec_left.items():
            if has_dept or grp != "department":
                tc.assertLessEqual(rem_h, 0, f"Unmet elective bucket {grp}: {rem_h}h")


class PathfinderEdgeCaseTests(SimpleTestCase):
    _SEM1 = ["HU111", "CS111", "MA111", "PH111", "IS231", "ST121"]
    _SEM2 = ["ST122", "IT111", "MA112", "MA113", "CS112", "HU112"]
    _Y2 = [
        "IS211", "CS213", "CS214", "IT221", "CS221", "CS241",
        "CS251", "IT222", "IT223", "IS240", "IT241", "HU334",
    ]
    _Y3 = [
        "IS351", "HU313", "IS312", "IS350", "IS360", "IS365",
        "IT322", "IS313", "IS352", "CS352", "CS460", "IS321",
    ]
    _Y4 = [
        "GP1", "GP2", "IS414", "IS448", "IS451", "IS421",
        "IS434", "HU323", "CS316", "IS333", "IS345", "IS422", "CS313",
    ]
    _P59 = [c for c in _SEM1 + _SEM2 + _Y2 if c not in ("HU112", "IS240", "IT241", "HU334")]
    _P60 = _SEM1 + _SEM2 + [
        "IS211", "CS213", "CS214", "IT221", "CS221",
        "CS241", "CS251", "IT222", "HU313",
    ]
    _P61_FALL = _SEM1 + _SEM2 + [
        "IS211", "CS213", "CS214", "IT221", "CS221",
        "CS241", "CS251", "IT222", "IT223",
    ]
    _P99_BASE = _SEM1 + _SEM2 + _Y2 + [
        "IS351", "HU313", "IS312", "IS350", "IS360", "IS365",
        "IT322", "IS313", "IS352", "CS352",
    ]

    @staticmethod
    def _course(
        code, credits=3, req_type="compulsory", req_group="faculty",
        term="both", prereqs=None, min_level=1, min_hours=0, is_active=True,
    ):
        return {
            "code": code, "credits": credits, "requirement_type": req_type,
            "requirement_group": req_group, "typical_term": term,
            "prerequisite_groups": prereqs or [], "min_level": min_level,
            "min_earned_hours": min_hours, "is_active": is_active,
        }

    @staticmethod
    def _payload(
        catalog=None, passed=(), in_prog=(), failed=(), earned=0, level=1,
        gpa=3.0, has_dept=True, dept="IS", electives=None, term="fall",
        completed=0, want=(), avoid=(), chosen=(), strict=False,
        max_cap=None, can_7th=False, standard_plan=None, settings_over=None,
    ):
        return {
            "courses": STANDARD_IS_CATALOG if catalog is None else catalog,
            "student": {
                "academic_level": level, "cgpa": gpa, "earned_hours": earned,
                "has_department": has_dept, "department": dept if has_dept else None,
                "can_take_7th_course": can_7th, "max_credits_per_term": max_cap,
            },
            "settings": {**BASE_SETTINGS, **(settings_over or {})},
            "starting_term": {
                "academic_year": 2026, "term": term,
                "completed_terms_count": completed,
            },
            "elective_hours_remaining": (
                {"general": 6, "faculty": 9, "department": 21}
                if electives is None else dict(electives)
            ),
            "passed_course_codes": list(passed),
            "in_progress_course_codes": list(in_prog),
            "failed_course_codes": list(failed),
            "preferences": {"want": list(want), "avoid": list(avoid)},
            "chosen_codes": list(chosen), "strict_chosen": strict,
            "standard_plan": standard_plan,
        }

    def _run(self, payload):
        plan = calculate_slack_cpm_path(payload)
        _assert_plan_invariants(self, plan, payload)
        return plan

    @staticmethod
    def _codes(sem):
        return {c["code"] for c in sem["courses"]}

    @staticmethod
    def _all_codes(plan):
        return {c["code"] for sem in plan["semesters"] for c in sem["courses"]}

    # --- 1. Adapter-contract coverage ---

    def test_adapter_format_none_plan_and_str_thresholds(self):
        p = self._payload(
            standard_plan=None,
            settings_over={"level_thresholds": {"1": 0, "2": 36, "3": 72, "4": 108}},
        )
        res = self._run(p)
        self.assertTrue(res["graduated"])
        self.assertEqual(res["estimated_semesters"], 8)

    def test_can_take_7th_course_good_standing(self):
        p = self._payload(passed=self._P61_FALL, earned=61, level=2, gpa=3.20, can_7th=True)
        res = self._run(p)
        self.assertEqual(len(res["semesters"][0]["courses"]), 7)
        self.assertEqual(res["semesters"][0]["total_credits"], 21)

    def test_can_take_7th_course_blocked_by_probation(self):
        p = self._payload(passed=self._P61_FALL, earned=61, level=2, gpa=1.80, can_7th=True)
        res = self._run(p)
        self.assertLessEqual(res["semesters"][0]["total_credits"], 12)
        self.assertLessEqual(len(res["semesters"][0]["courses"]), 4)

    def test_can_take_7th_course_respects_custom_cap(self):
        p = self._payload(
            passed=self._P61_FALL, earned=61, level=2,
            gpa=3.20, can_7th=True, max_cap=15,
        )
        res = self._run(p)
        self.assertLessEqual(res["semesters"][0]["total_credits"], 15)
        
    def test_probation_not_bypassed_by_custom_cap(self):
        p = self._payload(passed=self._P61_FALL, earned=61, level=2, gpa=1.80, can_7th=True, max_cap=15)
        res = self._run(p)
        self.assertLessEqual(res["semesters"][0]["total_credits"], 12)

    def test_summer_starting_term(self):
        p = self._payload(
            passed=self._SEM1 + self._SEM2, earned=34, level=1,
            term="summer", completed=2,
        )
        res = self._run(p)
        self.assertTrue(res["graduated"])
        types = [s["term_type"] for s in res["semesters"]]
        self.assertIn(types[0], ("fall", "summer"))
        for prev, nxt in zip(types, types[1:]):
            if prev in ("fall", "spring"):
                self.assertEqual(nxt, "spring" if prev == "fall" else "fall")
            else:
                self.assertIn(nxt, ("fall", "spring"))

    def test_gp1_min_earned_hours_102_gate(self):
        cat = [
            {**c, "min_earned_hours": 102} if c["code"] == "GP1" else c
            for c in STANDARD_IS_CATALOG
        ]
        r_99 = self._run(self._payload(
            catalog=cat, passed=self._P99_BASE, earned=99, level=4,
            electives={"general": 3, "faculty": 3, "department": 15},
        ))
        self.assertNotIn("GP1", self._codes(r_99["semesters"][0]))
        self.assertIn("GP1", self._all_codes(r_99))

        r_102 = self._run(self._payload(
            catalog=cat, passed=self._P99_BASE + ["CS460"], earned=102, level=4,
            electives={"general": 3, "faculty": 3, "department": 12},
        ))
        self.assertIn("GP1", self._codes(r_102["semesters"][0]))

    def test_department_min_hours_boundary_59_vs_60(self):
        dept_codes = {
            c["code"] for c in STANDARD_IS_CATALOG
            if c["requirement_group"] == "department"
        }
        r_59 = self._run(self._payload(passed=self._P59, earned=59, level=2))
        self.assertFalse(self._codes(r_59["semesters"][0]) & dept_codes)

        r_60 = self._run(self._payload(passed=self._P60, earned=60, level=2))
        self.assertTrue(self._codes(r_60["semesters"][0]) & dept_codes)

    # --- 2. Student states & numeric boundaries ---

    def test_gpa_exact_boundary_200_vs_199(self):
        r_200 = self._run(self._payload(passed=self._SEM1 + self._SEM2, earned=34, level=1, gpa=2.00))
        r_199 = self._run(self._payload(passed=self._SEM1 + self._SEM2, earned=34, level=1, gpa=1.99))
        self.assertEqual(r_200["semesters"][0]["total_credits"], 18)
        self.assertLessEqual(r_199["semesters"][0]["total_credits"], 12)

    def test_deep_probation_multi_term_recovery(self):
        r_rec = self._run(self._payload(passed=self._SEM1 + self._SEM2, earned=34, level=1, gpa=1.50))
        self.assertTrue(r_rec["graduated"])
        credits = [s["total_credits"] for s in r_rec["semesters"]]
        self.assertTrue(all(c <= 12 for c in credits[:3]))
        self.assertGreater(max(credits[3:]), 12)

        r_stay = self._run(self._payload(passed=self._P60, earned=60, level=2, gpa=0.80))
        self.assertTrue(r_stay["graduated"])
        self.assertTrue(all(s["total_credits"] <= 12 for s in r_stay["semesters"]))

    def test_senior_on_probation_stays_capped_at_12(self):
        passed = (
            self._SEM1 + self._SEM2 + self._Y2 + self._Y3
            + ["GP1", "IS414", "IS421", "IS434", "HU323", "CS313"]
        )
        p = self._payload(
            passed=passed, earned=123, level=4, gpa=1.80,
            term="spring", completed=7,
            electives={"general": 0, "faculty": 0, "department": 3},
        )
        res = self._run(p)
        self.assertLessEqual(res["semesters"][0]["total_credits"], 12)
        self.assertLessEqual(len(res["semesters"][0]["courses"]), 4)

    def test_skip_empty_season_still_graduates(self):
        cat = [self._course("SPR_ONLY", 3, "compulsory", "faculty", "spring")]
        res = self._run(self._payload(
            catalog=cat, term="fall",
            electives={"general": 0, "faculty": 0, "department": 0},
        ))
        self.assertTrue(res["graduated"])

    def test_past_benchmark_completed_10(self):
        res = self._run(self._payload(
            passed=self._SEM1 + self._SEM2 + self._Y2,
            earned=70, level=2, completed=10,
            electives={"general": 3, "faculty": 3, "department": 21},
        ))
        self.assertTrue(res["graduated"])
        self.assertFalse(res["is_on_track_with_peers"])

    def test_spring_start_freshman(self):
        res = self._run(self._payload(term="spring", gpa=None))
        self.assertTrue(res["graduated"])
        self.assertEqual(res["semesters"][0]["term_type"], "spring")

    def test_already_graduated_and_in_progress_finishes_degree(self):
        done = self._run(self._payload(
            passed=self._SEM1 + self._SEM2 + self._Y2 + self._Y3 + self._Y4,
            earned=144, level=4, completed=8,
            electives={"general": 0, "faculty": 0, "department": 0},
        ))
        self.assertTrue(done["graduated"])
        self.assertEqual(done["estimated_semesters"], 0)
        self.assertEqual(done["semesters"], [])

        ip_done = self._run(self._payload(
            passed=self._SEM1 + self._SEM2 + self._Y2 + self._Y3 + [
                c for c in self._Y4 if c not in ("GP2", "IS451")
            ],
            in_prog=["GP2", "IS451"], earned=138, level=4, completed=7,
            electives={"general": 0, "faculty": 0, "department": 0},
        ))
        self.assertTrue(ip_done["graduated"])
        self.assertEqual(ip_done["estimated_semesters"], 0)

    def test_in_progress_finishes_bucket_and_unlocks_60h_gate(self):
        r_bucket = self._run(self._payload(
            passed=self._SEM1 + self._SEM2 + self._Y2,
            in_prog=["HU323"], earned=70, level=2, term="spring", completed=4,
            electives={"general": 3, "faculty": 3, "department": 21},
        ))
        self.assertTrue(r_bucket["graduated"])
        self.assertNotIn("HU334", self._all_codes(r_bucket))

        dept_codes = {
            c["code"] for c in STANDARD_IS_CATALOG
            if c["requirement_group"] == "department"
        }
        r_gate = self._run(self._payload(
            passed=self._P59, in_prog=["HU112"],
            earned=59, level=2, term="spring", completed=3,
        ))
        self.assertTrue(self._codes(r_gate["semesters"][0]) & dept_codes)

    def test_in_progress_and_failed_overlap(self):
        res = self._run(self._payload(
            passed=self._SEM1 + self._SEM2,
            in_prog=["IS211", "HU334"],
            failed=["IS211", "HU334", "CS213"],
            earned=34, level=1, completed=2,
        ))
        self.assertTrue(res["graduated"])
        self.assertFalse({"IS211", "HU334"} & self._all_codes(res))

    # --- 3. Preferences, chosen_codes, & catalog shapes ---

    def test_preferences_avoid_all_conflicts_and_undeclared_dept(self):
        r_avoid = self._run(self._payload(
            passed=self._SEM1 + self._SEM2 + self._Y2 + self._Y3,
            earned=105, level=3, completed=6,
            electives={"general": 3, "faculty": 3, "department": 9},
            avoid=["HU323", "CS313", "CS322", "CS371", "IS421", "IS434", "IS422", "IS435"],
        ))
        self.assertTrue(r_avoid["graduated"])

        r_conf = self._run(self._payload(
            passed=self._SEM1 + self._SEM2 + self._Y2,
            earned=70, level=2, completed=4,
            electives={"general": 3, "faculty": 3, "department": 21},
            want=["CS322", "CS111"], avoid=["CS322", "IS312"],
        ))
        self.assertTrue(r_conf["graduated"])
        self.assertIn("IS312", self._all_codes(r_conf))
        self.assertNotIn("CS111", self._all_codes(r_conf))

        r_undec = self._run(self._payload(
            passed=self._SEM1 + self._SEM2, earned=34, level=1,
            has_dept=False, completed=2, want=["IS312", "IS421"],
        ))
        self.assertTrue(r_undec["graduated"])

    def test_strict_empty_bad_and_overcap_chosen_codes(self):
        r_empty = self._run(self._payload(
            passed=self._SEM1 + self._SEM2, earned=34, level=1,
            completed=2, chosen=[], strict=True,
        ))
        self.assertTrue(r_empty["graduated"])
        self.assertEqual(r_empty["semesters"][0]["courses"], [])

        r_bad = self._run(self._payload(
            passed=self._SEM1 + self._SEM2, earned=34, level=1,
            completed=2, chosen=["NOPE999", "CS111", "CS241", "HU323"], strict=False,
        ))
        self.assertTrue(r_bad["graduated"])
        self.assertIn("HU323", self._codes(r_bad["semesters"][0]))

        r_cap = self._run(self._payload(
            passed=self._SEM1 + self._SEM2, earned=34, level=1, gpa=1.70,
            completed=2, chosen=["IS211", "CS213", "CS214", "IT221", "CS221"], strict=True,
        ))
        self.assertTrue(r_cap["graduated"])
        self.assertLessEqual(r_cap["semesters"][0]["total_credits"], 12)

    def test_or_and_prereqs_inactive_impossible_and_2h_probation(self):
        cat_logic = [
            self._course("A"), self._course("B"),
            self._course("OR_C", prereqs=[["A"], ["B"]]),
            self._course("AND_D", prereqs=[["A", "B"]]),
        ]
        r_oa = self._run(self._payload(
            catalog=cat_logic, passed=["B"], earned=3,
            electives={"general": 0, "faculty": 0, "department": 0},
        ))
        self.assertTrue(r_oa["graduated"])
        self.assertIn("OR_C", self._codes(r_oa["semesters"][0]))
        self.assertNotIn("AND_D", self._codes(r_oa["semesters"][0]))
        self.assertIn("AND_D", self._codes(r_oa["semesters"][1]))

        cat_imp = [
            self._course("C1", term="fall"),
            self._course("E_OFF", req_type="elective", is_active=False),
            self._course("E_ON", req_type="elective", is_active=True),
        ]
        r_imp = self._run(self._payload(
            catalog=cat_imp, electives={"general": 0, "faculty": 6, "department": 0},
        ))
        self.assertFalse(r_imp["graduated"])
        self.assertNotIn("E_OFF", self._all_codes(r_imp))

        cat_2h = [
            self._course("E2", credits=2, req_type="elective", req_group="general"),
            self._course("E3", credits=3, req_type="elective", req_group="general"),
            *(self._course(f"C{i}") for i in range(1, 6)),
        ]
        r_2h = self._run(self._payload(
            catalog=cat_2h, gpa=1.80,
            electives={"general": 2, "faculty": 0, "department": 0},
        ))
        self.assertTrue(r_2h["graduated"])
        self.assertLessEqual(r_2h["semesters"][0]["total_credits"], 12)

    # --- 4. Regression tests for the 3 scoring fixes ---

    def test_fix1_want_boost_1_5_does_not_beat_urgent_compulsory(self):
        cat = [
            self._course("COMP_A"),
            self._course("COMP_B", prereqs=[["COMP_A"]]),
            self._course("COMP_C", prereqs=[["COMP_B"]]),
            self._course("ELEC_W", req_type="elective", req_group="general"),
            self._course("ELEC_P1", req_type="elective", req_group="general"),
            self._course("ELEC_P2", req_type="elective", req_group="general"),
        ]
        res = self._run(self._payload(
            catalog=cat, electives={"general": 3, "faculty": 0, "department": 0},
            completed=4, max_cap=3, want=["ELEC_W"],
        ))
        self.assertEqual(self._codes(res["semesters"][0]), {"COMP_A"})

    def test_fix2_term_aware_and_live_category_slack(self):
        cat_a = [
            self._course("COMP_X"),
            self._course("COMP_Y", prereqs=[["COMP_X"]]),
            self._course("F1", req_type="elective", req_group="general", term="fall"),
            self._course("F2", req_type="elective", req_group="general", term="fall"),
            self._course("S1", req_type="elective", req_group="general", term="spring"),
            self._course("S2", req_type="elective", req_group="general", term="spring"),
        ]
        r_a = self._run(self._payload(
            catalog=cat_a, electives={"general": 9, "faculty": 0, "department": 0},
            completed=5, max_cap=3,
        ))
        self.assertEqual(self._codes(r_a["semesters"][0]), {"COMP_X"})

        cat_b = [
            self._course("COMP_MID"),
            *(self._course(f"E{i}", req_type="elective", req_group="general") for i in range(1, 5)),
        ]
        r_b = self._run(self._payload(
            catalog=cat_b, electives={"general": 9, "faculty": 0, "department": 0},
            completed=6, max_cap=6,
        ))
        self.assertIn("COMP_MID", self._codes(r_b["semesters"][0]))
        self.assertEqual(len(self._codes(r_b["semesters"][0]) - {"COMP_MID"}), 1)

    def test_fix3_compulsory_feeder_tie_breaker(self):
        cat = [
            self._course("A_ELEC_FEED"),
            self._course("E_CHILD", req_type="elective", req_group="general", prereqs=[["A_ELEC_FEED"]]),
            self._course("Z_COMP_FEED"),
            self._course("C_CHILD", prereqs=[["Z_COMP_FEED"]]),
        ]
        res = self._run(self._payload(
            catalog=cat, electives={"general": 3, "faculty": 0, "department": 0},
            completed=0, max_cap=3,
        ))
        self.assertEqual(self._codes(res["semesters"][0]), {"Z_COMP_FEED"})
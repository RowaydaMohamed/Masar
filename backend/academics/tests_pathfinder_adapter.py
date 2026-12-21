from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from academics import services
from academics.models import (
    Course,
    CourseOffering,
    CoursePrerequisite,
    CreditLimitRule,
    DegreeRequirement,
    Department,
    DepartmentCourse,
    Enrollment,
    GradeScale,
    LevelThreshold,
    SavedGraduationPlan,
    Semester,
    Student,
    StudentCoursePreference,
    StudentDepartmentChange,
    StudentSemesterRecord,
)
from academics.pathfinder_adapter import (
    build_pathfinder_inputs,
    is_course_compulsory_for_student,
    recalculate_student_plan,
)

User = get_user_model()


class PathfinderAdapterIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Reference tables
        GradeScale.objects.bulk_create([
            GradeScale(letter="A", points=Decimal("4.00"), min_score=Decimal("90.00"), is_passing=True),
            GradeScale(letter="B", points=Decimal("3.00"), min_score=Decimal("80.00"), is_passing=True),
            GradeScale(letter="C", points=Decimal("2.00"), min_score=Decimal("70.00"), is_passing=True),
            GradeScale(letter="D", points=Decimal("1.00"), min_score=Decimal("50.00"), is_passing=True),
            GradeScale(letter="F", points=Decimal("0.00"), min_score=Decimal("0.00"), is_passing=False),
        ])
        LevelThreshold.objects.bulk_create([
            LevelThreshold(level=1, min_earned_hours=0),
            LevelThreshold(level=2, min_earned_hours=36),
            LevelThreshold(level=3, min_earned_hours=72),
            LevelThreshold(level=4, min_earned_hours=108),
        ])
        CreditLimitRule.objects.bulk_create([
            CreditLimitRule(min_cgpa=None, max_cgpa=Decimal("2.00"), max_credits=12),
            CreditLimitRule(min_cgpa=Decimal("2.00"), max_cgpa=None, max_credits=18),
        ])

        cls.dept_is = Department.objects.create(code="IS", name="Information Systems", is_active=True)
        cls.dept_it = Department.objects.create(code="IT", name="Information Technology", is_active=True)

        DegreeRequirement.objects.bulk_create([
            DegreeRequirement(scope="general", department=None, type="elective", required_hours=3),
            DegreeRequirement(scope="faculty", department=None, type="elective", required_hours=3),
            DegreeRequirement(scope="department", department=cls.dept_is, type="elective", required_hours=3),
            DegreeRequirement(scope="department", department=cls.dept_it, type="elective", required_hours=3),
        ])

        # Semesters (future deadline so register_course succeeds)
        now = timezone.now()
        cls.summer_2025 = Semester.objects.create(
            academic_year=2025, term=Semester.Term.SUMMER,
            start_date=date(2025, 7, 1), end_date=date(2025, 8, 30),
            registration_deadline=now - timedelta(days=300),
            is_current=False, is_closed=True,
        )
        cls.fall_2025 = Semester.objects.create(
            academic_year=2025, term=Semester.Term.FALL,
            start_date=date(2025, 9, 1), end_date=date(2026, 1, 15),
            registration_deadline=now - timedelta(days=200),
            is_current=False, is_closed=False,
        )
        cls.current_sem = Semester.objects.create(
            academic_year=2026, term=Semester.Term.FALL,
            start_date=date(2026, 9, 1), end_date=date(2027, 1, 15),
            registration_deadline=now + timedelta(days=30),
            is_current=True, is_closed=False,
        )
        cls.summer_2026 = Semester.objects.create(
            academic_year=2026, term=Semester.Term.SUMMER,
            start_date=date(2027, 7, 1), end_date=date(2027, 8, 30),
            registration_deadline=now + timedelta(days=30),
            is_current=False, is_closed=False,
        )

        # Minimal catalog (explicit min_earned_hours=0 to avoid model default of 8)
        cls.cs111 = Course.objects.create(
            code="CS111", name="Intro CS", credit_hours=3,
            requirement_group="faculty", requirement_type="compulsory",
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        cls.cs112 = Course.objects.create(
            code="CS112", name="Prog 1", credit_hours=3,
            requirement_group="faculty", requirement_type="compulsory",
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        cls.hu111 = Course.objects.create(
            code="HU111", name="Humanities 1", credit_hours=3,
            requirement_group="general", requirement_type="compulsory",
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        cls.gen_e1 = Course.objects.create(
            code="HU301", name="Gen Elec 1", credit_hours=3,
            requirement_group="general", requirement_type="elective",
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        cls.gen_e2 = Course.objects.create(
            code="HU302", name="Gen Elec 2", credit_hours=3,
            requirement_group="general", requirement_type="elective",
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        cls.fac_e1 = Course.objects.create(
            code="CS301", name="Fac Elec 1", credit_hours=3,
            requirement_group="faculty", requirement_type="elective",
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        cls.or_target = Course.objects.create(
            code="CS220", name="OR Target", credit_hours=3,
            requirement_group="faculty", requirement_type="compulsory",
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        # Group 1 = (CS111 AND HU111), Group 2 = (HU301)
        CoursePrerequisite.objects.bulk_create([
            CoursePrerequisite(course=cls.or_target, prerequisite=cls.hu111, group=1),
            CoursePrerequisite(course=cls.or_target, prerequisite=cls.cs111, group=1),
            CoursePrerequisite(course=cls.or_target, prerequisite=cls.gen_e1, group=2),
        ])

        cls.dept_shared = Course.objects.create(
            code="IS310", name="Shared Dept Course", credit_hours=3,
            requirement_group="department", requirement_type=None,
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        cls.dept_elec = Course.objects.create(
            code="IS320", name="Dept Elective", credit_hours=3,
            requirement_group="department", requirement_type=None,
            min_level=1, min_earned_hours=0, typical_term="both",
        )
        # Compulsory in IS, elective in IT
        DepartmentCourse.objects.bulk_create([
            DepartmentCourse(department=cls.dept_is, course=cls.dept_shared, type="compulsory"),
            DepartmentCourse(department=cls.dept_is, course=cls.dept_elec, type="elective"),
            DepartmentCourse(department=cls.dept_it, course=cls.dept_shared, type="elective"),
            DepartmentCourse(department=cls.dept_it, course=cls.dept_elec, type="elective"),
        ])

    def _make_student(self, uid="20260001", dept=None):
        user = User.objects.create_user(username=uid, password="pw")
        return Student.objects.create(
            user=user,
            university_id=uid,
            full_name=f"Student {uid}",
            academic_level=1,
            department=dept,
            admission_semester=self.fall_2025,
        )

    @staticmethod
    def _all_planned_codes(plan):
        return {
            c["code"]
            for sem in plan.plan_data["semesters"]
            for c in sem["courses"]
        }

    def test_build_inputs_undeclared_avoid_guardrail_and_prereq_groups(self):
        student = self._make_student(dept=None)
        StudentCoursePreference.objects.create(
            student=student, course=self.cs111, kind=StudentCoursePreference.Kind.AVOID
        )
        StudentCoursePreference.objects.create(
            student=student, course=self.gen_e1, kind=StudentCoursePreference.Kind.AVOID
        )

        inputs = build_pathfinder_inputs(student)

        self.assertFalse(inputs["student"]["has_department"])
        self.assertEqual(inputs["elective_hours_remaining"]["department"], 0)
        codes = {c["code"] for c in inputs["courses"]}
        self.assertNotIn("IS310", codes)
        # Compulsory AVOID is filtered out; elective AVOID is kept
        self.assertNotIn("CS111", inputs["preferences"]["avoid"])
        self.assertIn("HU301", inputs["preferences"]["avoid"])
        # Prerequisite groups sorted by group number and code
        or_meta = next(c for c in inputs["courses"] if c["code"] == "CS220")
        self.assertEqual(or_meta["prerequisite_groups"], [["CS111", "HU111"], ["HU301"]])

    def test_build_inputs_probation_split_and_failed_retake_deduplication(self):
        student = self._make_student(dept=self.dept_is)
        off_fall_1 = CourseOffering.objects.create(course=self.cs111, semester=self.fall_2025, status="closed")
        off_fall_2 = CourseOffering.objects.create(course=self.cs112, semester=self.fall_2025, status="closed")
        off_fall_3 = CourseOffering.objects.create(course=self.gen_e1, semester=self.fall_2025, status="closed")
        off_cur_1 = CourseOffering.objects.create(course=self.cs111, semester=self.current_sem, status="open")

        Enrollment.objects.create(
            student=student, offering=off_fall_1, status=Enrollment.Status.FAILED,
            score=Decimal("40.00"), grade_letter="F", grade_points=Decimal("0.00"),
        )
        Enrollment.objects.create(
            student=student, offering=off_fall_2, status=Enrollment.Status.FAILED,
            score=Decimal("35.00"), grade_letter="F", grade_points=Decimal("0.00"),
        )
        Enrollment.objects.create(
            student=student, offering=off_fall_3, status=Enrollment.Status.COMPLETED,
            score=Decimal("82.00"), grade_letter="B", grade_points=Decimal("3.00"),
        )
        Enrollment.objects.create(
            student=student, offering=off_cur_1, status=Enrollment.Status.REGISTERED,
        )

        inputs = build_pathfinder_inputs(student)

        self.assertEqual(inputs["student"]["earned_hours"], 3)
        self.assertEqual(inputs["elective_hours_remaining"]["general"], 0)
        self.assertEqual(inputs["in_progress_course_codes"], ["CS111"])
        # CS111 is in progress so it must not remain in failed_course_codes
        self.assertEqual(inputs["failed_course_codes"], ["CS112"])
        # Below probation CGPA (1.00 < 2.00): normal cap=18, probation cap=12, 7th disabled
        self.assertEqual(inputs["settings"]["default_credit_cap"], 18)
        self.assertEqual(inputs["settings"]["probation_max_credits"], 12)
        self.assertFalse(inputs["student"]["can_take_7th_course"])

    def test_build_inputs_summer_excluded_from_completed_terms_and_starts_in_fall(self):
        student = self._make_student(dept=self.dept_is)
        # One closed Fall record + one closed Summer record
        StudentSemesterRecord.objects.create(
            student=student, semester=self.fall_2025, level_at_time=1,
            department_at_time=self.dept_is, credits_attempted=3, credits_earned=3,
            cumulative_earned_hours=3, semester_gpa=Decimal("3.50"), cumulative_gpa=Decimal("3.50"),
        )
        StudentSemesterRecord.objects.create(
            student=student, semester=self.summer_2025, level_at_time=1,
            department_at_time=self.dept_is, credits_attempted=3, credits_earned=3,
            cumulative_earned_hours=6, semester_gpa=Decimal("3.50"), cumulative_gpa=Decimal("3.50"),
        )

        # Make summer_2026 the active semester with a registered course
        self.current_sem.is_current = False
        self.current_sem.save(update_fields=["is_current"])
        self.summer_2026.is_current = True
        self.summer_2026.save(update_fields=["is_current"])

        off_sum = CourseOffering.objects.create(course=self.cs112, semester=self.summer_2026, status="open")
        Enrollment.objects.create(student=student, offering=off_sum, status=Enrollment.Status.REGISTERED)

        inputs = build_pathfinder_inputs(student)
        self.assertEqual(inputs["starting_term"]["term"], "summer")
        self.assertEqual(inputs["starting_term"]["completed_terms_count"], 1)
        self.assertEqual(inputs["in_progress_course_codes"], ["CS112"])

        # Requires the is_summer guard in academics/pathfinder.py
        plan = recalculate_student_plan(student)
        self.assertEqual(plan.plan_data["semesters"][0]["term_type"], "fall")
        self.assertNotIn("CS112", self._all_planned_codes(plan))

    def test_stability_gate_preserves_and_invalidates_correctly(self):
        student = self._make_student(dept=self.dept_is)
        plan = recalculate_student_plan(student)

        # Inject a sentinel marker; preserved iff Stability Gate keeps the saved layout
        plan.plan_data["semesters"][0]["courses"][0]["_sentinel"] = True
        plan.save(update_fields=["plan_data"])

        rerun = recalculate_student_plan(student)
        self.assertTrue(rerun.plan_data["semesters"][0]["courses"][0].get("_sentinel"))

        # 1. Wrong projected_graduation_term breaks gate
        rerun.projected_graduation_term = "2099/2100 spring"
        rerun.save(update_fields=["projected_graduation_term"])
        rebuilt = recalculate_student_plan(student)
        self.assertNotIn("_sentinel", rebuilt.plan_data["semesters"][0]["courses"][0])

        # 2. Tampered credit_cap on term 0 breaks gate
        rebuilt.plan_data["semesters"][0]["courses"][0]["_sentinel"] = True
        rebuilt.plan_data["semesters"][0]["credit_cap"] = 9
        rebuilt.save(update_fields=["plan_data"])
        rebuilt2 = recalculate_student_plan(student)
        self.assertNotIn("_sentinel", rebuilt2.plan_data["semesters"][0]["courses"][0])

        # 3. Newly registered course breaks gate and disappears from future plan
        rebuilt2.plan_data["semesters"][0]["courses"][0]["_sentinel"] = True
        rebuilt2.save(update_fields=["plan_data"])
        off = CourseOffering.objects.create(course=self.cs111, semester=self.current_sem, status="open")
        services.register_course(student, off)
        rebuilt3 = recalculate_student_plan(student)
        self.assertNotIn("_sentinel", rebuilt3.plan_data["semesters"][0]["courses"][0])
        self.assertNotIn("CS111", self._all_planned_codes(rebuilt3))

    def test_services_hooks_set_department_grading_withdraw_and_close_semester(self):
        student = self._make_student(dept=self.dept_it)
        self.assertFalse(is_course_compulsory_for_student(student, self.dept_shared))

        # AVOID allowed while IS310 is elective in IT; switching to IS must strip it & recalc
        StudentCoursePreference.objects.create(
            student=student, course=self.dept_shared, kind=StudentCoursePreference.Kind.AVOID
        )
        services.set_department(student, self.dept_is)
        student.refresh_from_db()
        self.assertTrue(is_course_compulsory_for_student(student, self.dept_shared))
        self.assertFalse(
            StudentCoursePreference.objects.filter(student=student, course=self.dept_shared).exists()
        )
        self.assertTrue(
            StudentDepartmentChange.objects.filter(
                student=student, from_department=self.dept_it, to_department=self.dept_is
            ).exists()
        )
        plan = SavedGraduationPlan.objects.get(student=student)
        self.assertFalse(plan.is_stale)
        self.assertIn("IS310", self._all_planned_codes(plan))

        # register_course marks stale; pass keeps stale; fail recalculates; withdraw recalculates
        off1 = CourseOffering.objects.create(course=self.cs111, semester=self.current_sem, status="open")
        off2 = CourseOffering.objects.create(course=self.cs112, semester=self.current_sem, status="open")
        off3 = CourseOffering.objects.create(course=self.hu111, semester=self.current_sem, status="open")

        e1 = services.register_course(student, off1)
        plan.refresh_from_db()
        self.assertTrue(plan.is_stale)

        services.post_grade(e1, Decimal("92.00"))
        plan.refresh_from_db()
        self.assertTrue(plan.is_stale)

        e2 = services.register_course(student, off2)
        services.post_grade(e2, Decimal("40.00"))
        plan.refresh_from_db()
        self.assertFalse(plan.is_stale)
        self.assertIn("CS112", self._all_planned_codes(plan))

        e3 = services.register_course(student, off3)
        services.withdraw_course(e3)
        plan.refresh_from_db()
        self.assertFalse(plan.is_stale)
        self.assertIn("HU111", self._all_planned_codes(plan))

        # close_semester creates record and recalculates plan (no remaining REGISTERED rows)
        off_past = CourseOffering.objects.create(course=self.gen_e1, semester=self.fall_2025, status="closed")
        Enrollment.objects.create(
            student=student, offering=off_past, status=Enrollment.Status.COMPLETED,
            score=Decimal("90.00"), grade_letter="A", grade_points=Decimal("4.00"),
        )
        services.close_semester(self.fall_2025)
        self.fall_2025.refresh_from_db()
        self.assertTrue(self.fall_2025.is_closed)
        self.assertTrue(
            StudentSemesterRecord.objects.filter(student=student, semester=self.fall_2025).exists()
        )
        plan.refresh_from_db()
        self.assertFalse(plan.is_stale)
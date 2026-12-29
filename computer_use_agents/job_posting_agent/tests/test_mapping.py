from pathlib import Path

from job_posting_agent.mapping import diff, load_spec, plan, shown

SPEC = load_spec(Path(__file__).parents[1] / "job_spec.yaml")


def test_each_board_gets_what_it_can_take():
    p = plan(SPEC)
    assert not p["worknest"].blocked and p["worknest"].expected["skills"].count(",") == 6
    hl = p["hireloop"]
    assert hl.expected["skills"] == "Product discovery, B2B SaaS, Telematics, SQL, Experimentation"
    assert hl.expected["description"] == SPEC["description_short"].strip() and len(hl.expected["description"]) <= 1000
    assert hl.expected["experience"] == "5-8 years" and hl.expected["salary"] == "₹30-40 LPA"
    assert hl.form["hide_salary"] == "no" and len(hl.notes) == 2


def test_a_range_that_fits_no_band_blocks_that_board_only():
    p = plan({**SPEC, "salary_lpa": {"min": 28, "max": 36}})
    assert p["hireloop"].blocked and not p["worknest"].blocked


def test_hidden_pay_is_expected_only_when_the_spec_says_so():
    assert plan({**SPEC, "show_salary": False})["hireloop"].expected["salary"] == "Hidden"


def test_preview_diff():
    raw = '<h1 data-field="title">Senior Product Manager, Fleet Platform</h1><dd data-field="salary">Hidden</dd>'
    page = shown(raw)
    exp = {"title": "Senior Product Manager, Fleet Platform", "salary": "₹30-40 LPA", "city": "Bengaluru"}
    problems = diff(exp, page)
    assert problems == ['salary: shows "Hidden", spec says "₹30-40 LPA"', 'city: shows "(missing)", spec says "Bengaluru"']

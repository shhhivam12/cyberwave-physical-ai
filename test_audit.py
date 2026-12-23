import audit


def setup_function():
    global site, chair, walking
    site = audit.load()
    chair, walking = site["bodies"]["wheelchair"], site["bodies"]["walking"]


def test_walking_visitor_reaches_everything():
    assert audit.access(site, walking) == set(site["destinations"])


def test_wheelchair_is_locked_out_of_three_rooms():
    assert audit.access(site, chair) == {"Reception", "Consultation"}


def test_first_fix_is_free():
    first = audit.plans(site, chair)[0]
    assert first["cost"] == 0
    assert "Lab" in first["reached"]


def test_last_step_reaches_everything():
    assert audit.plans(site, chair)[-1]["reached"] == set(site["destinations"])


def test_ramp_that_fills_the_corridor_is_not_a_fix():
    ramped = audit.apply(site, [("ramp_sill", "pharmacy_door", 0)])
    assert "Pharmacy" not in audit.access(ramped, chair)
    assert "Pharmacy" in audit.access(ramped, walking)


def test_low_sill_ramp_does_fit():
    for door in site["doors"]:
        if door["id"] == "pharmacy_door":
            door["sill"] = 0.05
    ramped = audit.apply(site, [("ramp_sill", "pharmacy_door", 0)])
    assert "Pharmacy" in audit.access(ramped, chair)


def test_fixes_do_not_change_the_original():
    before = audit.access(site, chair)
    audit.apply(site, audit.candidate_fixes(site, chair))
    assert audit.access(site, chair) == before

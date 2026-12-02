from g13d.config.macro import Step
from g13d.config.macro_edit import History, partner, replace_key

STEPS = [Step.press("KEY_LEFTSHIFT"), Step.delay(20), Step.press("KEY_B"), Step.tap("KEY_LEFTSHIFT"),
         Step.release("KEY_B"), Step.release("KEY_LEFTSHIFT")]


def test_partner_both_ways():
    assert partner(STEPS, 0) == 5 and partner(STEPS, 5) == 0
    assert partner(STEPS, 2) == 4 and partner(STEPS, 4) == 2
    assert partner(STEPS, 1) is None and partner(STEPS, 3) is None


def test_partner_nested_and_unbalanced():
    s = [Step.press("KEY_A"), Step.press("KEY_A"), Step.release("KEY_A"), Step.release("KEY_A")]
    assert partner(s, 0) == 3 and partner(s, 1) == 2 and partner(s, 2) == 1
    assert partner([Step.press("KEY_A")], 0) is None


def test_replace_key_changes_the_pair():
    out = replace_key(STEPS, 4, "KEY_C")
    assert out[2] == Step.press("KEY_C") and out[4] == Step.release("KEY_C")
    assert out[0] == STEPS[0] and STEPS[2] == Step.press("KEY_B")      # original untouched
    assert replace_key(STEPS, 3, "KEY_X")[3] == Step.tap("KEY_X")
    assert replace_key(STEPS, 1, "KEY_X") == STEPS                       # a wait has no key


def test_history_undo_redo_and_coalescing():
    h = History()
    a, b, c = [Step.delay(1)], [Step.delay(2)], [Step.delay(3)]
    h.push(a)
    h.push(b, tag=("delay", 0))
    h.push(b, tag=("delay", 0))           # same spin: one entry
    assert h.undo(c) == b and h.undo(b) == a and h.undo(a) is None
    assert h.redo(a) == b and h.redo(b) == c and not h.can_redo
    h.undo(c)
    h.push(a)                            # a new change drops the redo branch
    assert not h.can_redo


def test_merge_taps_fast_typing():
    from g13d.config.macro_edit import merge_taps
    # "test" typed fast: T and E overlap, then E and S
    s = [Step.press("KEY_T"), Step.delay(50), Step.press("KEY_E"), Step.delay(30), Step.release("KEY_T"), Step.delay(50),
         Step.press("KEY_S"), Step.delay(20), Step.release("KEY_E"), Step.delay(80), Step.release("KEY_S"),
         Step.delay(20), Step.tap("KEY_T")]
    assert merge_taps(s) == [Step.tap("KEY_T"), Step.delay(50), Step.tap("KEY_E"), Step.delay(80), Step.tap("KEY_S"),
                             Step.delay(120), Step.tap("KEY_T")]


def test_merge_taps_keeps_modifiers_mouse_and_long_holds():
    from g13d.config.macro_edit import merge_taps
    shift_t = [Step.press("KEY_LEFTSHIFT"), Step.press("KEY_T"), Step.release("KEY_LEFTSHIFT"), Step.release("KEY_T")]
    assert merge_taps(shift_t) == [Step.press("KEY_LEFTSHIFT"), Step.tap("KEY_T"), Step.release("KEY_LEFTSHIFT")]
    drag = [Step.press("BTN_LEFT"), Step.delay(20), Step.release("BTN_LEFT")]
    assert merge_taps(drag) == drag
    walk = [Step.press("KEY_W"), Step.delay(300), Step.tap("KEY_SPACE"), Step.delay(300), Step.release("KEY_W")]
    assert merge_taps(walk) == walk
    assert merge_taps([Step.press("KEY_A")]) == [Step.press("KEY_A")]


# ---- hold rows ---------------------------------------------------------------------------------
from g13d.config.macro_edit import move_row, remove_rows, rows, selected_indices, set_hold_ms  # noqa: E402

P, R, T, D = Step.press, Step.release, Step.tap, Step.delay


def test_rows_group_press_and_release():
    steps = [P("KEY_RIGHTSHIFT"), D(140), R("KEY_RIGHTSHIFT")]
    [hold] = rows(steps)
    assert (hold.kind, hold.start, hold.end, hold.ms, hold.keys_inside) == ("hold", 0, 2, 140, False)
    # keys pressed meanwhile get rows of their own under the hold
    steps = [P("KEY_LEFTSHIFT"), T("KEY_A"), D(50), T("KEY_B"), R("KEY_LEFTSHIFT"), T("KEY_C")]
    t = rows(steps)
    assert [(r.kind, r.start, r.end, r.depth) for r in t] == [
        ("hold", 0, 4, 0), ("step", 1, 1, 1), ("step", 2, 2, 1), ("step", 3, 3, 1), ("step", 5, 5, 0)]
    assert t[0].ms == 50 and t[0].keys_inside


def test_rows_nested_and_overlapping():
    nested = [P("KEY_LEFTCTRL"), P("KEY_LEFTSHIFT"), T("KEY_T"), R("KEY_LEFTSHIFT"), R("KEY_LEFTCTRL")]
    assert [(r.kind, r.depth) for r in rows(nested)] == [("hold", 0), ("hold", 1), ("step", 2)]
    # overlapping keys (fast typing) cannot be held one by the other: plain rows, except what nests
    overlap = [P("KEY_T"), P("KEY_E"), R("KEY_T"), R("KEY_E")]
    assert [r.kind for r in rows(overlap)] == ["step"] * 4
    lone = [P("KEY_A"), T("KEY_B")]                                   # a press never released
    assert [r.kind for r in rows(lone)] == ["step", "step"]


def test_block_operations():
    steps = [T("KEY_X"), P("KEY_LEFTSHIFT"), T("KEY_A"), R("KEY_LEFTSHIFT"), T("KEY_Y")]
    t = rows(steps)                       # X, hold(1..3), A, Y
    assert selected_indices(t, [1]) == [1, 2, 3]
    assert selected_indices(t, [0, 3]) == [0, 4]
    assert remove_rows(steps, t, [1]) == [T("KEY_X"), T("KEY_Y")]
    # move the hold block down past Y, then X into the hold, then the hold onto its own key (no move)
    assert move_row(steps, t, 1, 3) == [T("KEY_X"), T("KEY_Y"), P("KEY_LEFTSHIFT"), T("KEY_A"), R("KEY_LEFTSHIFT")]
    assert move_row(steps, t, 0, 2) == [P("KEY_LEFTSHIFT"), T("KEY_A"), T("KEY_X"), R("KEY_LEFTSHIFT"), T("KEY_Y")]
    assert move_row(steps, t, 1, 2) == steps
    assert move_row(steps, t, 3, 1) == [T("KEY_X"), T("KEY_Y"), P("KEY_LEFTSHIFT"), T("KEY_A"), R("KEY_LEFTSHIFT")]


def test_set_hold_ms():
    steps = [P("KEY_A"), D(30), D(20), R("KEY_A")]
    [hold] = rows(steps)
    assert hold.ms == 50
    assert set_hold_ms(steps, hold, 200) == [P("KEY_A"), D(200), R("KEY_A")]
    assert set_hold_ms(steps, hold, 0) == [P("KEY_A"), R("KEY_A")]


def test_clipboard_text_roundtrip():
    from g13d.config.macro_edit import steps_from_text, steps_to_text
    steps = [P("KEY_LEFTSHIFT"), T("KEY_A"), D(40), R("KEY_LEFTSHIFT")]
    assert steps_from_text(steps_to_text(steps)) == steps
    assert steps_from_text("hello") is None
    assert steps_from_text("steps = []") is None
    assert steps_from_text('steps = [{ jump = "KEY_A" }]') is None

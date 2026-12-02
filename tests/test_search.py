from g13d.config.library import ActionLibrary
from g13d.config.model import Action, Profile
from g13d.config.search import find_bindings


def test_find_bindings_in_every_profile():
    a = Profile("Alpha")
    a.set_binding(1, "G5", Action.key("KEY_I"))
    a.library.add(Action.key("KEY_I"), "Inventaire")
    a.set_binding(2, "G1", Action.macro("Craft"))
    a.set_binding(1, "G2", Action.combo("KEY_LEFTCTRL", "KEY_C"))
    b = Profile("Beta")
    b.set_binding(3, "STICK_UP", Action.key("KEY_I"))
    b.set_binding(1, "G7", Action.key("KEY_F5"))
    glib = ActionLibrary()
    glib.add(Action.key("KEY_F5"), "Quick save")
    profiles = [a, b]

    hits = find_bindings(profiles, glib, "inventaire")
    assert [(h.profile, h.mode, h.control, h.label) for h in hits] == [("Alpha", 1, "G5", "Inventaire")]
    # by key: both profiles; Beta has no name for it, so the action is described
    assert {(h.profile, h.control) for h in find_bindings(profiles, glib, "KEY_I")} == {("Alpha", "G5"), ("Beta", "STICK_UP")}
    assert find_bindings(profiles, glib, "quick SAVE")[0].control == "G7"          # global names, case ignored
    assert find_bindings(profiles, glib, "craft")[0].mode == 2                     # macro name
    a.set_binding(1, "G3", Action.key("KEY_LEFTCTRL"))
    assert [h.control for h in find_bindings(profiles, glib, "ctrl c")] == ["G2"]  # every word, a word of its own
    assert find_bindings(profiles, glib, "inv")[0].control == "G5"                 # beginning of a word
    assert find_bindings(profiles, glib, "ctrl x") == []
    assert find_bindings(profiles, glib, "   ") == []
    # the GUI adds the layout-aware label (AZERTY: KEY_Q types A)
    assert find_bindings([Profile("P", modes={1: {"G1": Action.key("KEY_Q")}})], glib, "A",
                         extra=lambda act: "A" if act.keys == ("KEY_Q",) else "")[0].control == "G1"

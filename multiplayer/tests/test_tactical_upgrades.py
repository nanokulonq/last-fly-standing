"""Interactions of tactical drops with team damage, classes and lifecycle."""
import json
import math
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import game as g
from test_upgrade_expansion import fighting, grant


def shoot_boss(game, player, **kwargs):
    game.balls = [g.Ball(game.man_x - 1, game.man_y + 4, 70, 0, player.color, player.id, **kwargs)]
    game._move_balls(.1)


def test_mark_increases_team_damage_on_only_the_marked_boss_and_refreshes():
    game, p, ally = fighting(weak_spot_mark_duration=.3)
    grant(game, p, "weak_spot")
    shoot_boss(game, p)
    assert p.damage_dealt == 1.5
    game._damage_boss("boss", 2, ally.id)
    assert ally.damage_dealt == 3
    game.final_phase = game.bruno_active = True
    game._damage_boss("bruno", 2, ally.id)
    assert ally.damage_dealt == 5
    first = game.pickups.marks["boss"]
    game.tick(.1)
    game._mark_boss(p, "boss")
    assert game.pickups.marks["boss"] > first
    game._eliminate(p, "out")
    game.tick(.31)
    before = ally.damage_dealt
    game._damage_boss("boss", 2, ally.id)
    assert ally.damage_dealt - before == 2


@pytest.mark.parametrize("weapon", ["eye_laser", "lightning", "cryo"])
def test_beams_mark_on_contact_without_waiting_for_a_whole_damage_point(weapon):
    game, p, _ = fighting()
    grant(game, p, "weak_spot")
    grant(game, p, weapon)
    assert game.set_fire(p.id, True, game.man_x + 10, game.man_y + 5)
    game.tick(g.TICK)
    assert "boss" in game.pickups.marks
    assert game.snapshot()["marks"][0]["target"] == "boss"


def test_writing_timur_neither_marks_nor_splits_nor_takes_damage():
    game, p, _ = fighting()
    for kind in ("weak_spot", "mutation"):
        grant(game, p, kind)
    game.bruno_active = True
    shoot_boss(game, p)
    assert game.boss_hp == game.boss_max_hp
    assert not game.pickups.marks and not game.balls


def test_ghost_protects_every_damage_source_without_spending_class_shields_or_rewind():
    game, p, _ = fighting(ghost_duration=.2)
    p.class_id = "armored"
    grant(game, p, "rewind")
    grant(game, p, "ghost")
    assert not game._damage(p, 100, "any hazard")
    assert p.hp == p.max_hp and p.skills.chitin and "rewind" in p.effects
    assert game.snapshot()["players"][0]["ghost"]
    game.tick(.21)
    assert game._damage(p, 100, "hazard") and not p.skills.chitin


def test_ghost_crosses_solid_hazards_without_learning_or_colliding():
    game, p, _ = fighting(boss="zhukov")
    grant(game, p, "ghost")
    p.x, p.y, p.dx = 10, 30, 1
    game.zhukov_obstacles = [{"x": 20, "y": 30, "w": 19, "h": 5, "style": 1}]
    game._move_flies(1)
    assert p.x == 48 and p.learning_until == 0


def test_decoy_redirects_existing_homing_and_new_tongue_and_expires_with_local_blast():
    game, p, ally = fighting(decoy_duration=.3, decoy_blast_radius=18)
    grant(game, p, "decoy")
    lure = game.pickups.decoys[0]
    p.x += 40
    assert game._closest_fly() is lure
    assert game._attack_target(p.id) is lure
    assert game._attack_target(ally.id) is lure
    game.tongue_state, game.tongue_timer = "idle", 0
    game._update_tongue(.01)
    assert game.tongue_target == lure.id and game.tongue_spot == lure.center
    near = g.Arrow(lure.x + 3, lure.y + 2, 0)
    far = g.Arrow(180, 3, 0)
    game.arrows = [near, far]
    game.tick(.31)
    assert not game.pickups.decoys and game.pickups.decoy_blasts
    assert near not in game.arrows and far in game.arrows
    assert game._attack_target(lure.id) is None
    assert game._closest_fly().id > 0


@pytest.mark.parametrize("boss", ["mentor", "krios", "zhukov"])
def test_decoy_is_a_valid_target_for_every_encounter(boss):
    game, p, _ = fighting(boss=boss)
    grant(game, p, "decoy")
    lure = game.pickups.decoys[0]
    p.x, p.y = 170, 50
    if boss == "mentor":
        game.mentor_torpedo_timer = 0
        game.tick(g.TICK)
        assert any(t.target_id == lure.id for t in game.torpedoes)
    elif boss == "krios":
        game._spawn_krios_drones()
        assert all(d.target_id == lure.id for d in game.krios_drones if d.kind == "geran")
        game._move_krios_drones(.1, {})
    else:
        assert game._zhukov_target() is lure
        game._throw_zhukov_keyboard()
        assert game.flying_keyboards


def test_last_chance_scales_smoothly_and_last_heart_accelerates_both_owner_and_brood():
    game, p, _ = fighting()
    grant(game, p, "last_chance")
    for hp, power in ((3, 1), (2, 3), (1, 5), (.5, 5)):
        p.hp = hp
        before = p.damage_dealt
        game._damage_boss("boss", 2, p.id)
        assert p.damage_dealt - before == 2 * power
        assert game._class_attack_cooldown(p) == game.settings.attack_cooldown / (2 if hp <= 1 else 1)
    assert game.snapshot()["players"][0]["last_chance"]
    p.class_id, p.skills.brood = "queen", 3
    game.attack(p.id, 120, 30)
    assert len(game.balls) == 4
    p.hp = 2
    assert not game.snapshot()["players"][0]["last_chance"]


def test_mutation_splits_once_with_screen_aspect_and_carries_fire_and_ownership():
    game, p, _ = fighting()
    grant(game, p, "mutation")
    shoot_boss(game, p, kind="fire", damage=2)
    assert len(game.balls) == 2
    for b in game.balls:
        assert b.owner_id == p.id and b.kind == "fire" and b.damage == 1 and b.mutated
        assert math.hypot(b.vx, b.vy * 2) == pytest.approx(g.BALL_SPEED)
        assert abs(math.degrees(math.atan2(b.vy * 2, b.vx))) == pytest.approx(25)
    before = p.damage_dealt
    game._move_balls(.1)
    assert len(game.balls) <= 2 and p.damage_dealt == before


@pytest.mark.parametrize("weapon", ["eye_laser", "lightning", "cryo"])
def test_queen_copies_beams_with_damage_coefficient_and_mutation(weapon):
    game, p, _ = fighting(lightning_chain_damage=0)
    p.class_id, p.skills.brood = "queen", 3
    p.x, p.y = 40, 30
    game.man_x, game.man_y = 90, 20
    grant(game, p, "mutation")
    grant(game, p, weapon)
    game.set_fire(p.id, True, 100, 28)
    groups = game._weapon_ray_groups(p)
    assert len(groups) == 4
    assert [power for _, power in groups] == [1, .5, .5, .5]
    assert len(game.snapshot()["players"][0]["weapon_rays"]) == (8 if weapon == "eye_laser" else 4)
    game.tick(.1)
    assert game.balls and all(b.mutated for b in game.balls)
    assert game.use_skill(p.id, "e")
    assert len(game._weapon_ray_groups(p)) == 1


def test_rewind_restores_old_position_and_health_once_with_grace_and_short_trail():
    game, p, _ = fighting(rewind_seconds=.5, rewind_grace=.2)
    grant(game, p, "rewind")
    old = p.x, p.y, p.hp
    game.tick(.6)
    p.x, p.y, p.hp = 50, 45, 1
    assert game._damage(p, 100, "lethal")
    assert p.alive and (p.x, p.y, p.hp) == old
    assert "rewind" not in p.effects and not p.rewind_history
    assert game.snapshot()["rewind_trails"]
    assert not game._damage(p, 100, "same frame")
    game.tick(.21)
    assert game._damage(p, 100, "second lethal") and not p.alive


def test_early_rewind_uses_pickup_state_and_pause_does_not_age_history_or_effects():
    game, p, _ = fighting()
    grant(game, p, "rewind")
    old = p.x, p.y, p.hp
    until = p.effects["rewind"].expires_at
    elapsed = game.elapsed
    game._begin_scene("bruno_intro")
    game.tick(.5)
    assert game.elapsed == elapsed and p.effects["rewind"].expires_at == until
    assert not game._damage(p, 100, "scene")
    game.phase, game.scene = g.PLAYING, ""
    p.x += 10
    assert game._damage(p, 100, "first frame lethal")
    assert (p.x, p.y, p.hp) == old


def test_tactical_effects_freeze_in_scene_and_reset_on_new_attempt():
    game, p, _ = fighting()
    for kind in ("weak_spot", "ghost", "decoy", "last_chance", "mutation", "rewind"):
        grant(game, p, kind)
    game._mark_boss(p, "boss")
    game._begin_scene("bruno_intro")
    assert not game.pickups.marks
    remaining = {k: e.expires_at - game.elapsed for k, e in p.effects.items()}
    game.tick(.5)
    assert remaining == {k: e.expires_at - game.elapsed for k, e in p.effects.items()}
    game._end_defeat()
    game.start(p.id)
    assert not p.effects and not p.rewind_history and not p.rewind_until
    assert not game.pickups.decoys and not game.pickups.rewind_trails


def test_full_settings_message_still_fits_websocket_budget():
    from app import MAX_MESSAGE_CHARS
    assert len(json.dumps({"t": "settings", "values": asdict(g.RoomSettings())})) < MAX_MESSAGE_CHARS


def test_queen_laser_damage_and_focus_include_all_companions():
    game, p, _ = fighting()
    p.class_id, p.skills.brood = "queen", 3
    p.x, p.y = 40, 30
    game.man_x, game.man_y = 90, 20
    grant(game, p, "eye_laser")
    for _ in range(5):
        assert game.set_fire(p.id, True, 100, 28)
        game.tick(.2)
    assert p.damage_dealt == 25  # 10 DPS + three companions at 5 DPS each.
    game.use_skill(p.id, "q", 100, 28)
    assert [power for _, power in game._weapon_ray_groups(p)] == [1, 1, 1, 1]


def test_mutated_branch_can_hit_the_other_boss_without_resplitting():
    game, p, _ = fighting()
    grant(game, p, "mutation")
    game.man_x, game.man_y = 80, 20
    game.final_phase = game.bruno_active = True
    game.bruno_x, game.bruno_y = 130, 32
    shoot_boss(game, p)
    assert len(game.balls) == 2
    before = game.bruno_hp
    game._move_balls(1)
    assert game.bruno_hp == before - .5
    assert len(game.balls) <= 2 and all(b.mutated for b in game.balls)


def test_lethal_mutation_hit_does_not_leak_children_into_a_cutscene():
    game, p, _ = fighting()
    grant(game, p, "mutation")
    game.boss_hp = game.boss_max_hp / 2 + .5
    shoot_boss(game, p)
    assert game.phase == g.CUTSCENE and not game.balls


def test_decoy_blast_removes_whole_visible_projectiles_without_exploding_them():
    from zhukov import TheoryQuestion, FlyingKeyboard
    from krios import KriosGuitar, KriosDrone
    game, p, _ = fighting()
    grant(game, p, "decoy")
    decoy = game.pickups.decoys[0]
    x, y = decoy.center
    game.questions = [TheoryQuestion("test", x, y, 0, 0, 0)]
    game.flying_keyboards = [FlyingKeyboard(x, y, 0, 0)]
    game.torpedoes = [g.Torpedo(x, y, 0, p.id)]
    game.krios_guitars = [KriosGuitar(x, y, 0, 0, 0, game.elapsed)]
    game.krios_drones = [KriosDrone(x, y, 0, p.id, game.elapsed)]
    before = p.hp, game.boss_hp
    game._explode_decoy(decoy)
    assert not any((game.questions, game.flying_keyboards, game.torpedoes,
                    game.krios_guitars, game.krios_drones))
    assert (p.hp, game.boss_hp) == before


def test_last_chance_also_maximizes_damage_when_room_has_only_one_heart():
    game, p, _ = fighting(player_hp=1)
    grant(game, p, "last_chance")
    assert game._last_chance_power(p) == 5


def test_ghost_covers_its_final_swept_step_but_not_the_next_step():
    game, p, _ = fighting(ghost_duration=.1, arrow_damage=1)
    grant(game, p, "ghost")
    game.arrows = [g.Arrow(p.x + 3, p.y + 2, 1)]
    game.tick(.1)
    assert p.hp == 3 and not game.snapshot()["players"][0]["ghost"]
    game.tick(.001)
    assert p.hp == 2


def test_rewind_grace_splits_a_large_tick_at_the_exact_immunity_boundary():
    game, p, _ = fighting(rewind_grace=.2, arrow_damage=1)
    grant(game, p, "rewind")
    game._damage(p, 100, "lethal")
    game.arrows = [g.Arrow(p.x + 3, p.y + 2, 1)]
    game.tick(.2)
    assert p.hp == 3
    game.tick(.001)
    assert p.hp == 2


def test_rewind_during_movement_stops_at_the_restored_position():
    game, p, _ = fighting(mouth_damage=1)
    grant(game, p, "rewind")
    old = p.x, p.y
    p.x, p.y = game.mouth[0] - 3, game.mouth[1] - 2
    p.hp, p.dx = 1, 1
    game._move_flies(.1)
    assert p.alive and p.hp == 3 and (p.x, p.y) == old
    assert not p.in_mouth


def test_zero_direct_fire_damage_still_allows_configured_burning():
    game, p, _ = fighting(fire_damage=0, burn_dps=4)
    grant(game, p, "fire")
    p.x, p.y = game.man_x - 4, game.man_y + 2
    assert game.attack(p.id, game.man_x + 10, game.man_y + 4)
    game._move_balls(.1)
    assert game.boss_hp == game.boss_max_hp
    game.tick(.25)
    assert p.damage_dealt == 1


def test_krios_guitar_tracks_the_decoy_during_windup_and_lunge():
    game, p, _ = fighting(boss="krios")
    grant(game, p, "decoy")
    decoy = game.pickups.decoys[0]
    p.x, p.y = 180, 50
    game.krios_ult_timer = 0
    game._prepare_krios_guitar()
    assert game.krios_guitar_target == decoy.id
    game._update_krios_guitar(.3)
    dx = decoy.center[0] - (game.man_x + g.KRIOS_W - 4)
    dy = (decoy.center[1] - (game.man_y + 10)) * 2
    assert game.krios_guitar_target_angle == pytest.approx(math.atan2(dy, dx))
    game._update_krios_guitar(.3)
    before = math.hypot(decoy.center[0] - (game.man_x + g.KRIOS_W / 2),
                        (decoy.center[1] - (game.man_y + g.KRIOS_H / 2)) * 2)
    game._update_krios_guitar(.1)
    after = math.hypot(decoy.center[0] - (game.man_x + g.KRIOS_W / 2),
                       (decoy.center[1] - (game.man_y + g.KRIOS_H / 2)) * 2)
    assert after < before


def test_krios_jump_waits_for_guitar_to_finish_then_can_target_decoy():
    game, p, _ = fighting(boss="krios")
    grant(game, p, "decoy")
    decoy = game.pickups.decoys[0]
    game.krios_guitar_state, game.krios_jump_timer = "warning", 0
    game._update_krios_jump(.01)
    assert game.krios_jump_remaining == 0
    game.krios_guitar_state = "idle"
    game._update_krios_jump(.01)
    assert game.krios_jump_remaining > 0
    assert game.krios_jump_to == (max(0, min(g.W - g.KRIOS_W, decoy.center[0] - g.KRIOS_W / 2)),
                                  max(0, min(g.H - g.KRIOS_H, decoy.center[1] - g.KRIOS_H / 2)))


def test_krios_bruno_keeps_healing_the_boss_while_decoy_is_active():
    from krios import KriosBruno
    game, p, _ = fighting(boss="krios")
    grant(game, p, "decoy")
    game.krios_phase = 5
    bruno = KriosBruno(2, 2, "left", 0, 0, game.elapsed,
                        laser_state="firing", laser_timer=2)
    game.krios_brunos = [bruno]
    hp = game.boss_hp
    game._update_krios_brunos(.1, {})
    assert game.boss_hp == hp + max(1, round(game.settings.laser_damage * 2))
    assert bruno.aim == (game.man_x + g.KRIOS_W / 2, game.man_y + g.KRIOS_H / 2)
    assert p.hp == p.max_hp


def test_decoy_blast_also_removes_new_krios_healing_gifts():
    from krios import KriosGift
    game, p, _ = fighting(boss="krios")
    grant(game, p, "decoy")
    decoy = game.pickups.decoys[0]
    near = KriosGift(*decoy.center, "draft", game.elapsed)
    far = KriosGift(180, 50, "job", game.elapsed)
    game.krios_gifts = [near, far]
    hp = game.boss_hp
    game._explode_decoy(decoy)
    assert game.krios_gifts == [far] and game.boss_hp == hp


def test_last_chance_bonus_applies_to_brood_shots_against_krios_healers():
    from krios import KriosBruno
    game, p, _ = fighting(boss="krios")
    p.class_id = "queen"
    grant(game, p, "last_chance")
    p.hp = 1
    bruno = KriosBruno(60, 40, "left", 0, 0, game.elapsed)
    game.krios_brunos = [bruno]
    game.balls = [g.Ball(58, 42, 70, 0, p.color, p.id,
                         damage=game.settings.queen_brood_damage)]
    game._move_balls(.1)
    assert bruno.hp == bruno.max_hp - game.settings.queen_brood_damage * 5

"""Automated tests for SimKit Core + Schedules module (runs under Python 3.7)."""
import copy
import json
import os
import sys
import time
import types

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJ, 'core'))
sys.path.insert(0, os.path.join(PROJ, 'modules', 'schedules'))
sys.path.insert(0, os.path.join(PROJ, 'modules', 'baby_care'))
sys.path.insert(0, os.path.join(PROJ, 'modules', 'homework_faster'))
sys.path.insert(0, os.path.join(PROJ, 'modules', 'devoted'))
sys.path.insert(0, os.path.join(PROJ, 'modules', 'ww_relationship'))


def _install_game_stubs():
    m_et = types.ModuleType('event_testing')
    m_etr = types.ModuleType('event_testing.results')

    class TestResult:
        def __init__(self, result, reason=''):
            self.result = bool(result)
            self.reason = reason

        def __bool__(self):
            return self.result

    m_etr.TestResult = TestResult
    sys.modules['event_testing'] = m_et
    sys.modules['event_testing.results'] = m_etr

    m_int = types.ModuleType('interactions')
    m_base = types.ModuleType('interactions.base')
    m_si = types.ModuleType('interactions.base.super_interaction')

    class SuperInteraction:
        @classmethod
        def _test(cls, target, context, *args, **kwargs):
            return TestResult(True)

    m_si.SuperInteraction = SuperInteraction
    m_ctx = types.ModuleType('interactions.context')

    class InteractionContext:
        SOURCE_AUTONOMY = 1
        SOURCE_PIE_MENU = 2
        SOURCE_SCRIPT = 3
        SOURCE_POSTURE_GRAPH = 4
        SOURCE_SCRIPT_WITH_USER_INTENT = 5

        def __init__(self, sim, source, priority=None, insert_strategy=None):
            self.sim = sim
            self.source = source

    class QueueInsertStrategy:
        LAST = 'last'
        NEXT = 1

    m_ctx.InteractionContext = InteractionContext
    m_ctx.QueueInsertStrategy = QueueInsertStrategy
    m_prio = types.ModuleType('interactions.priority')

    class Priority:
        High = 2

    m_prio.Priority = Priority
    sys.modules['interactions'] = m_int
    sys.modules['interactions.base'] = m_base
    sys.modules['interactions.base.super_interaction'] = m_si
    sys.modules['interactions.context'] = m_ctx
    sys.modules['interactions.priority'] = m_prio

    for name in ('alarms', 'date_and_time', 'services'):
        sys.modules[name] = types.ModuleType(name)


def make_aff(name, recipe_name=None, is_picker=False):
    attrs = {}
    if recipe_name:
        attrs['recipe'] = types.SimpleNamespace(__name__=recipe_name, recipe_tags=())
    base = (object,)
    if is_picker:
        class PickerBase:
            pass
        base = (PickerBase,)
    return type(name, base, attrs)


def run_tests():
    _install_game_stubs()

    # Load packages without triggering Sims 4 Zone hooks
    for pkg_name, pkg_dir in [
        ('simkit_core', os.path.join(PROJ, 'core', 'simkit_core')),
        ('simkit_schedules', os.path.join(PROJ, 'modules', 'schedules', 'simkit_schedules')),
    ]:
        p = types.ModuleType(pkg_name)
        p.__path__ = [pkg_dir]
        sys.modules[pkg_name] = p

    from simkit_core import game, paths, registry
    import tempfile
    paths._base = tempfile.gettempdir()
    from simkit_schedules import autonomy_block, classify, config, runner, schedule

    # 1. Registry module registration & disable/enable toggle
    toggled = []
    registry._hub = dict(registry.DEFAULT_HUB)
    registry.register_module('schedules', '模拟人日程表', '1.0.0', on_set_enabled=lambda en: toggled.append(en))
    assert any(m['id'] == 'schedules' for m in registry.loaded_modules_summary())
    assert registry.is_module_enabled('schedules')

    # 2. Quick meals / Yogurt blocked EVEN during active EAT block when cooking=False
    c = classify.Classifier(config.KEYWORDS)
    r = runner.RUNNER
    r.classifier = c
    raw_sched = [{
        'id': 1, 'name': 'Schedule 1', 'enabled': True,
        'members': [{'id': 101, 'name': 'Test Sim'}],
        'autonomy': {
            'eating': False, 'sleeping': False, 'showering': True, 'cooking': False,
            'working': True, 'homework': True, 'carry_over': True, 'required_carry': True,
        },
        'blocks': [
            {'task': 'sleep', 'start': '00:00', 'end': '06:30'},
            {'task': 'eat', 'start': '06:30', 'end': '07:30'},
        ],
    }]
    r.schedules, errs = schedule.parse_schedules(raw_sched)
    assert not errs
    r._sched_by_id = {s.id: s for s in r.schedules}
    r.any_autonomy_limits = True
    autonomy_block.clear_cache()

    fake_info = types.SimpleNamespace(sim_id=101, first_name='Test', last_name='Sim')
    fake_sim = types.SimpleNamespace(sim_id=101, sim_info=fake_info, si_state=[], queue=[], inventory_component=[])
    r.states[101] = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')

    assert autonomy_block.block_reason(make_aff('generic_consume_food'), fake_sim) is None
    assert autonomy_block.block_reason(make_aff('fridge_GrabLeftovers'), fake_sim) is None
    assert autonomy_block.block_reason(make_aff('fridge_GrabSnackAutonomously'), fake_sim) is not None
    assert autonomy_block.block_reason(make_aff('generic_fridge', recipe_name='recipe_Food_QuickMeal_Yogurt'), fake_sim) is not None

    # Disabling schedules module in hub immediately disables autonomy blocking!
    registry._hub['disabled_modules'] = ['schedules']
    assert autonomy_block.block_reason(make_aff('fridge_GrabSnackAutonomously'), fake_sim) is None
    registry._hub['disabled_modules'] = []

    # 3. Sleep carry-over rules:
    # - When Sim is NOT sleeping at block end (status='pending'), sleep NEVER carries over (never starts sleep outside window!)
    # - When Sim IS currently sleeping (status='running') and carry_over is allowed, sleep continues without interrupting,
    #   and the moment they wake up (_handle_sleep_idle on carry key), it marks 'done' without pushing sleep again!
    st_sleep_idle = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
    st_sleep_idle.status = 'pending'
    assert not r._can_carry(st_sleep_idle, r.schedules)

    st_sleep_running = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
    st_sleep_running.status = 'running'
    assert r._can_carry(st_sleep_running, r.schedules)

    # Carried-over sleep: in_required_sleep is False (free to wake up naturally) and waking up marks 'done' without restarting!
    st_sleep_carry = runner.TaskState((1, ('carry', 0), 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
    st_sleep_carry.status = 'running'
    r.states[101] = st_sleep_carry
    assert not r.in_required_sleep(101)
    r._handle_sleep_idle(fake_sim, st_sleep_carry, was_active=True)
    assert st_sleep_carry.status == 'done'
    r.states[101] = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')

    # 4. Forced eating prefers prepared food & leftovers, never pushes snacks when cooking=False
    pushed = []

    class FakeObj:
        def __init__(self, oid, name, affs, in_use=False):
            self.id = oid
            self.definition = types.SimpleNamespace(name=name)
            self._super_affordances = affs
            self.in_use = in_use
            self.inventory_component = []
            self.position = types.SimpleNamespace(__sub__=lambda s, o: types.SimpleNamespace(magnitude=lambda: 1.0))

    aff_snack = make_aff('fridge_GrabSnackAutonomously')
    aff_left = make_aff('fridge_GrabLeftovers')
    aff_grab = make_aff('generic_food_Grab')

    orig_lot, orig_inv, orig_tod, orig_push = game.lot_objects, game.inventory_objects, game.is_toddler, game.push
    try:
        game.is_toddler = lambda info: False
        game.inventory_objects = lambda sim: []
        platter = FakeObj(201, 'foodMulti_Pasta', [aff_grab], in_use=True)
        fridge = FakeObj(202, 'fridge_Modern', [aff_snack, aff_left], in_use=True)
        game.lot_objects = lambda: [fridge, platter]
        game.push = lambda sim, aff, obj: (pushed.append((obj.id, aff.__name__)), aff in (aff_grab, aff_left))[1]

        st = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
        assert r._start_eat(fake_sim, st, give_up=6)
        assert pushed == [(201, 'generic_food_Grab')]

        pushed.clear()
        game.lot_objects = lambda: [fridge]
        r._tick_cache = {}   # the next minute
        st2 = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
        assert r._start_eat(fake_sim, st2, give_up=6)
        assert pushed == [(202, 'fridge_GrabLeftovers')]

        # 5. Forced sleep tests:
        # (a) sleep_in_bed blocks sofa_Nap/bathtub_Nap, NEVER blocks sleep_Passive or SleepMixer_Dream!
        config._config = copy.deepcopy(config.DEFAULT_CONFIG)
        config._config['settings']['sleep_in_bed'] = True
        autonomy_block._bed_cache = {'t': 9999999999.0, 'v': True}
        r.states.clear()
        assert autonomy_block.block_reason(make_aff('sofa_Nap'), fake_sim) is not None
        assert autonomy_block.block_reason(make_aff('bathtub_Nap'), fake_sim) is not None
        assert autonomy_block.block_reason(make_aff('sleep_Passive'), fake_sim) is None or 'prefer sleeping in a bed' not in autonomy_block.block_reason(make_aff('sleep_Passive'), fake_sim)
        assert autonomy_block.block_reason(make_aff('SleepMixer_Dream'), fake_sim) is None or 'prefer sleeping in a bed' not in autonomy_block.block_reason(make_aff('SleepMixer_Dream'), fake_sim)

        # (b) During REQUIRED sleep, autonomous skiing is BLOCKED while sleep_Passive/sim_Stand are ALLOWED!
        r.states[101] = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
        ski_reason = autonomy_block.block_reason(make_aff('snowSports_Ski_Beginner'), fake_sim)
        assert ski_reason is not None and 'required sleep' in ski_reason, ski_reason
        assert autonomy_block.block_reason(make_aff('sleep_Passive'), fake_sim) is None
        assert autonomy_block.block_reason(make_aff('SleepMixer_Dream'), fake_sim) is None
        assert autonomy_block.block_reason(make_aff('sim_Stand'), fake_sim) is None

        # (c) Double bed sharing: ONLY romantic partner/spouse can share an occupied double bed!
        # Non-romantic roommate/sibling must NOT share it and falls back to sofa instead!
        pushed.clear()
        part_busy = types.SimpleNamespace(id=3011, in_use=True)
        part_free = types.SimpleNamespace(id=3012, in_use=False)
        aff_butler = make_aff('bed_Sleep_Butler')
        aff_child = make_aff('bed_Autonomous_DoubleBed_Sleep_Child')
        aff_bed_sleep = make_aff('bed_sleep')
        aff_sofa = make_aff('sofa_Nap')

        spouse_sim = types.SimpleNamespace(sim_id=102, sim_info=types.SimpleNamespace(sim_id=102, spouse_sim_id=101, age='adult', gender=1))
        roommate_sim = types.SimpleNamespace(sim_id=103, sim_info=types.SimpleNamespace(sim_id=103, spouse_sim_id=None, age='adult', gender=1))
        fake_info.spouse_sim_id = 102
        fake_info.age = 'adult'
        fake_info.gender = 2

        double_bed = FakeObj(301, 'bedDouble_Modern', [aff_butler, aff_child, aff_bed_sleep], in_use=True)
        double_bed.parts = [part_busy, part_free]
        sofa = FakeObj(303, 'sofa_Living', [aff_sofa], in_use=False)
        game.lot_objects = lambda: [double_bed, sofa]
        orig_ch, orig_teen = game.is_child, game.is_teen_or_older
        try:
            game.is_child = lambda info: False
            game.is_teen_or_older = lambda info: True

            # Case 1: Sleeper is spouse -> allowed to share the double bed!
            double_bed.get_users = lambda sims_only=True: [spouse_sim]
            game.push = lambda sim, aff, obj: (pushed.append((getattr(obj, 'id', 0), aff.__name__)), aff is aff_bed_sleep)[1]
            st_sl = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
            r._start_sleep(fake_sim, st_sl)
            assert st_sl.status == 'queued', (st_sl.status, st_sl.note)
            assert pushed == [(3012, 'bed_sleep')], pushed

            # Case 2: Sleeper is non-romantic roommate -> must NOT share double bed, falls back to sofa!
            pushed.clear()
            double_bed.get_users = lambda sims_only=True: [roommate_sim]
            game.push = lambda sim, aff, obj: (pushed.append((getattr(obj, 'id', 0), aff.__name__)), aff is aff_sofa)[1]
            st_sl_rm = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
            r._start_sleep(fake_sim, st_sl_rm)
            assert st_sl_rm.status == 'queued'
            assert pushed == [(303, 'sofa_Nap')], pushed

            # (d) When ALL beds are full (or no bed exists), sleep_in_bed=True MUST fall back to sofa!
            pushed.clear()
            full_bed = FakeObj(302, 'bedSingle_Full', [aff_bed_sleep], in_use=True)
            game.lot_objects = lambda: [full_bed, sofa]
            autonomy_block._bed_cache = {'t': 0.0, 'v': False}
            r.states.clear()
            r.schedules[0].autonomy.add('sleeping')
            assert autonomy_block.block_reason(aff_sofa, fake_sim) is None
            r.schedules[0].autonomy.discard('sleeping')
            st_sl2 = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
            r._start_sleep(fake_sim, st_sl2)
            assert st_sl2.status == 'queued'
            assert pushed == [(303, 'sofa_Nap')], pushed

            # 6. Idle Sim on sim-stand / seating_Sit / sim_Chat MUST NOT be treated as 'following your order'!
            # And homework (suggest) must immediately push age-matched regular homework!
            from interactions.context import InteractionContext
            pushed.clear()
            stand_si = types.SimpleNamespace(
                affordance=make_aff('sim-stand'),
                context=InteractionContext(fake_sim, InteractionContext.SOURCE_POSTURE_GRAPH),
                visible=True,
            )
            chat_si = types.SimpleNamespace(
                affordance=make_aff('sim_Chat'),
                context=InteractionContext(fake_sim, InteractionContext.SOURCE_SCRIPT),
                visible=True,
            )
            fake_sim.si_state = [stand_si, chat_si]
            aff_hw_child = make_aff('book_Homework_Child-Regular')
            aff_hw_teen_extra = make_aff('book_Homework_Teen-ExtraCredit')
            aff_hw_teen_reg = make_aff('book_Homework_Teen-Regular')
            hw_book_child = FakeObj(401, 'book_Homework_Child', [aff_hw_child])
            hw_book_teen = FakeObj(402, 'book_Homework_Teen', [aff_hw_teen_extra, aff_hw_teen_reg])
            game.inventory_objects = lambda sim: [hw_book_teen]
            game.lot_objects = lambda: [hw_book_child]
            orig_age = game.age_name
            try:
                game.age_name = lambda info: 'teen'
                game.push = lambda sim, aff, obj: (pushed.append((obj.id, aff.__name__)), aff is aff_hw_teen_reg)[1]
                st_hw = runner.TaskState((1, 4, 10, 'homework', 'suggest'), 'homework', 0, 'Schedule 1', 'suggest')
                r._handle_homework_idle(fake_sim, st_hw, was_active=False, give_up=6)
                assert st_hw.status == 'queued', (st_hw.status, st_hw.note)
                assert pushed == [(402, 'book_Homework_Teen-Regular')], pushed
            finally:
                game.age_name = orig_age
                fake_sim.si_state = []

            # 7. generic_food_Grab_to_inventory must NEVER be picked by _is_valid_eat_aff,
            # and generic_Kneel must be treated as idle posture!
            assert not c.matches('generic_food_Grab_to_inventory', 'eat')
            assert r._is_valid_eat_aff(fake_sim, make_aff('generic_food_Grab_to_inventory'), allow_quick=False) is None
            kneel_si = types.SimpleNamespace(
                affordance=make_aff('generic_Kneel'),
                context=InteractionContext(fake_sim, InteractionContext.SOURCE_SCRIPT),
                visible=True,
            )
            assert game.is_idle_or_posture(kneel_si)
            assert not game.is_user_directed(kneel_si)

            # 8. Independent per-block autonomy & timeline switching:
            # 06:30-07:30 eat = require, 18:00-19:30 eat = suggest:
            # - 06:30-17:59 -> eating autonomy OFF (blocked!)
            # - 18:00-06:29 next day -> eating autonomy ON (allowed!)
            # - 06:30 next day -> eating autonomy OFF again!
            dual_raw = [{
                'id': 2, 'name': 'Dual Eat', 'enabled': True,
                'members': [{'id': 101, 'name': 'Test Sim'}],
                'autonomy': {'eating': True, 'cooking': False},
                'blocks': [
                    {'task': 'eat', 'start': '06:30', 'end': '07:30', 'mode': 'require'},
                    {'task': 'eat', 'start': '18:00', 'end': '19:30', 'mode': 'suggest'},
                ],
            }]
            dual_scheds, dual_errs = schedule.parse_schedules(dual_raw)
            assert not dual_errs
            ds = dual_scheds[0]
            assert ds.block_mode(ds.blocks[0]) == 'require'
            assert ds.block_mode(ds.blocks[1]) == 'suggest'
            assert ds.autonomy_on('eating') is False
            assert ds.autonomy_on('cooking') is False
            # Timeline checks:
            assert ds.autonomy_on('eating', dow=1, minute=6 * 60 + 30) is False   # 06:30 in require
            assert ds.autonomy_on('eating', dow=1, minute=8 * 60 + 0) is False    # 08:00 after require -> OFF
            assert ds.autonomy_on('eating', dow=1, minute=17 * 60 + 59) is False  # 17:59 still before suggest -> OFF
            assert ds.autonomy_on('eating', dow=1, minute=18 * 60 + 0) is True    # 18:00 suggest starts -> ON!
            assert ds.autonomy_on('eating', dow=1, minute=21 * 60 + 30) is True   # 21:30 after suggest -> ON!
            assert ds.autonomy_on('eating', dow=2, minute=3 * 60 + 0) is True     # 03:00 next day before 06:30 -> ON!
            assert ds.autonomy_on('eating', dow=2, minute=6 * 60 + 30) is False   # 06:30 next day require -> OFF again!

            # When all explicit eat blocks are 'suggest', autonomy_on('eating') is True even if legacy flag was False
            suggest_only_raw = [{
                'id': 3, 'name': 'Suggest Eat', 'enabled': True,
                'members': [{'id': 101, 'name': 'Test Sim'}],
                'autonomy': {'eating': False, 'cooking': False},
                'blocks': [
                    {'task': 'eat', 'start': '06:30', 'end': '07:30', 'mode': 'suggest'},
                    {'task': 'eat', 'start': '18:00', 'end': '19:30', 'mode': 'suggest'},
                ],
            }]
            so_scheds, so_errs = schedule.parse_schedules(suggest_only_raw)
            assert not so_errs
            assert so_scheds[0].block_mode(so_scheds[0].blocks[0]) == 'suggest'
            assert so_scheds[0].autonomy_on('eating') is True

            # 9. Independent per-block carry_over:
            # - require + carry_over=True: running carries over (not interrupted!), waiting/pending does NOT hijack next block!
            # - suggest + carry_over=True: missed/pending shower DOES carry over to idle time!
            # - bathtub_InfantBath_Give is NEVER blocked as adult's own shower!
            carry_raw = [{
                'id': 4, 'name': 'Per-Block Carry', 'enabled': True,
                'members': [{'id': 101, 'name': 'Test Sim'}],
                'autonomy': {'eating': False, 'showering': False, 'carry_over': False, 'required_carry': False},
                'blocks': [
                    {'task': 'eat', 'start': '06:30', 'end': '07:30', 'mode': 'require', 'carry_over': True},
                    {'task': 'eat', 'start': '18:00', 'end': '19:30', 'mode': 'require', 'carry_over': False},
                    {'task': 'shower', 'start': '22:00', 'end': '23:00', 'mode': 'suggest', 'carry_over': True},
                ],
            }]
            carry_scheds, carry_errs = schedule.parse_schedules(carry_raw)
            assert not carry_errs
            cs = carry_scheds[0]
            assert cs.block_carry_over(cs.blocks[0]) is True
            assert cs.block_carry_over(cs.blocks[1]) is False
            st_c0_run = runner.TaskState((4, 0, 10, 'eat', 'require'), 'eat', 0, 'Per-Block Carry', 'require')
            st_c0_run.status = 'running'
            st_c0_wait = runner.TaskState((4, 0, 10, 'eat', 'require'), 'eat', 0, 'Per-Block Carry', 'require')
            st_c0_wait.status = 'waiting'
            st_c1_run = runner.TaskState((4, 1, 10, 'eat', 'require'), 'eat', 0, 'Per-Block Carry', 'require')
            st_c1_run.status = 'running'
            st_sh_miss = runner.TaskState((4, 2, 10, 'shower', 'suggest'), 'shower', 0, 'Per-Block Carry', 'suggest')
            st_sh_miss.status = 'pending'
            assert r._can_carry(st_c0_run, carry_scheds) is True
            assert r._can_carry(st_c0_wait, carry_scheds) is False
            assert r._can_carry(st_c1_run, carry_scheds) is False
            assert r._can_carry(st_sh_miss, carry_scheds) is True

            # 10. Suggest + carry_over: when Energy or Hygiene >= 80%, NEVER carry over or push sleep/shower!
            # When Energy or Hygiene < 80%, DO allow carry-over when idle!
            sug_need_raw = [{
                'id': 5, 'name': 'Suggest Needs', 'enabled': True,
                'members': [{'id': 101, 'name': 'Test Sim'}],
                'autonomy': {'sleeping': True, 'showering': True, 'carry_over': True},
                'blocks': [
                    {'task': 'sleep', 'start': '00:00', 'end': '06:30', 'mode': 'suggest', 'carry_over': True},
                    {'task': 'shower', 'start': '22:00', 'end': '23:00', 'mode': 'suggest', 'carry_over': True},
                ],
            }]
            sn_scheds, sn_errs = schedule.parse_schedules(sug_need_raw)
            assert not sn_errs
            orig_need = game.need_percent
            try:
                # High energy (85%) & high hygiene (90%): must NOT carry over and must skip if already carried!
                game.need_percent = lambda s, t: 0.85 if t == 'sleep' else 0.90
                st_sl_hi = runner.TaskState((5, 0, 10, 'sleep', 'suggest'), 'sleep', 0, 'Suggest Needs', 'suggest')
                st_sh_hi = runner.TaskState((5, 1, 10, 'shower', 'suggest'), 'shower', 0, 'Suggest Needs', 'suggest')
                assert r._can_carry(st_sl_hi, sn_scheds, sim=fake_sim) is False
                assert r._can_carry(st_sh_hi, sn_scheds, sim=fake_sim) is False

                st_sl_carry_hi = runner.TaskState((5, ('carry', 0), 10, 'sleep', 'suggest'), 'sleep', 0, 'Suggest Needs', 'suggest')
                r._handle_sleep_idle(fake_sim, st_sl_carry_hi, was_active=False)
                assert st_sl_carry_hi.status == 'skipped'

                st_sh_carry_hi = runner.TaskState((5, ('carry', 1), 10, 'shower', 'suggest'), 'shower', 0, 'Suggest Needs', 'suggest')
                r._handle_shower(fake_sim, st_sh_carry_hi, running=[], queued=[], give_up=6)
                assert st_sh_carry_hi.status == 'skipped'

                # Low energy (40%) & low hygiene (50%): DO carry over missed suggest sleep/shower!
                game.need_percent = lambda s, t: 0.40 if t == 'sleep' else 0.50
                assert r._can_carry(st_sl_hi, sn_scheds, sim=fake_sim) is True
                assert r._can_carry(st_sh_hi, sn_scheds, sim=fake_sim) is True

                # 11. Forced ('require') tasks skip if motive is already FULL (>= 98%),
                # but do NOT skip if merely 85% (only suggest skips at 80%)!
                orig_motive = game.motive_percent
                try:
                    game.need_percent = lambda s, t: 0.99
                    game.motive_percent = lambda info, m: 0.99
                    st_req_sh = runner.TaskState((1, 3, 10, 'shower', 'require'), 'shower', 0, 'Schedule 1', 'require')
                    r._handle_shower(fake_sim, st_req_sh, running=[], queued=[], give_up=6)
                    assert st_req_sh.status == 'skipped'

                    st_req_eat = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                    r._handle_eat_idle(fake_sim, st_req_eat, was_active=False, give_up=6)
                    assert st_req_eat.status == 'skipped'

                    st_req_sl = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
                    r._handle_sleep_idle(fake_sim, st_req_sl, was_active=False)
                    assert st_req_sl.status == 'skipped'

                    # At 85% (not full), forced shower still runs (does not skip)
                    game.need_percent = lambda s, t: 0.85
                    st_req_sh85 = runner.TaskState((1, 3, 10, 'shower', 'require'), 'shower', 0, 'Schedule 1', 'require')
                    r._handle_shower(fake_sim, st_req_sh85, running=[], queued=[], give_up=6)
                    assert st_req_sh85.status != 'skipped'

                    # 12. generic_CribSleep (infant crib) must NEVER be pushed for non-infants (child/teen/adult),
                    # and if a queued bed fails/drops before running, failed_cands records it so next bed is tried!
                    crib_aff = make_aff('generic_CribSleep')
                    crib_obj = FakeObj(501, 'object_crib_Modern', [crib_aff])
                    assert r._is_valid_sleep_aff(fake_sim, crib_aff, obj=crib_obj) is None

                    bed_a = FakeObj(502, 'bedSingle_A', [aff_bed_sleep], in_use=False)
                    bed_b = FakeObj(503, 'bedSingle_B', [aff_bed_sleep], in_use=False)
                    game.lot_objects = lambda: [crib_obj, bed_a, bed_b]
                    pushed.clear()
                    game.need_percent = lambda s, t: 0.20
                    game.push = lambda sim, aff, obj: (pushed.append((getattr(obj, 'id', 0), aff.__name__)), True)[1]
                    st_retry = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
                    r._start_sleep(fake_sim, st_retry)
                    assert pushed[-1] == (502, 'bed_sleep'), pushed
                    # Simulate bed_a dropping from queue before running -> next retry MUST try bed_b (503)!
                    r._handle_sleep_idle(fake_sim, st_retry, was_active=True)
                    assert pushed[-1] == (503, 'bed_sleep'), pushed

                    # 13. Shower room privacy: two fixtures (shower + bathtub) in the SAME bathroom room
                    # must NOT be assigned to two Sims at the same time!
                    aff_sh = make_aff('shower_TakeShower')
                    aff_tb = make_aff('bathtub_TakeBath')
                    sh_r5 = FakeObj(601, 'shower_Modern', [aff_sh], in_use=True)
                    tb_r5 = FakeObj(602, 'bathtub_Modern', [aff_tb], in_use=False)
                    sh_r8 = FakeObj(603, 'shower_Guest', [aff_sh], in_use=False)
                    opts = {601: (sh_r5, aff_sh), 602: (tb_r5, aff_tb), 603: (sh_r8, aff_sh)}
                    orig_rid = game.room_id
                    try:
                        game.room_id = lambda o: 5 if o in (sh_r5, tb_r5) else 8
                        assert r._shower_room_busy(tb_r5, opts, exclude_sim_id=101) is True
                        assert r._shower_room_busy(sh_r8, opts, exclude_sim_id=101) is False
                    finally:
                        game.room_id = orig_rid

                    # 14. During a forced 'eat' block, autonomous baby/toddler feeding (unscheduled child)
                    # must be blocked so the adult eats first! Once eat is done, baby care is allowed again!
                    r.states[101] = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                    feed_reason = autonomy_block.block_reason(make_aff('infant_Feed_Bottle'), fake_sim)
                    assert feed_reason is not None and 'before baby care' in feed_reason, feed_reason
                    r.states[101].status = 'done'
                    assert autonomy_block.block_reason(make_aff('infant_Feed_Bottle'), fake_sim) is None

                    # 15. Exact bed-sharing rules:
                    # - YoungAdult+: MUST be romantic partners/spouses (already tested above!)
                    # - Teen or younger (minors): SAME SEX allowed, OPPOSITE SEX forbidden!
                    # - Mixed (YoungAdult+ with minor): forbidden!
                    boy_child = types.SimpleNamespace(sim_id=701, sim_info=types.SimpleNamespace(sim_id=701, age='child', gender=1, spouse_sim_id=None))
                    girl_child = types.SimpleNamespace(sim_id=702, sim_info=types.SimpleNamespace(sim_id=702, age='child', gender=2, spouse_sim_id=None))
                    boy_teen = types.SimpleNamespace(sim_id=703, sim_info=types.SimpleNamespace(sim_id=703, age='teen', gender=1, spouse_sim_id=704))
                    girl_teen = types.SimpleNamespace(sim_id=704, sim_info=types.SimpleNamespace(sim_id=704, age='teen', gender=2, spouse_sim_id=703))
                    girl_teen2 = types.SimpleNamespace(sim_id=705, sim_info=types.SimpleNamespace(sim_id=705, age='teen', gender=2, spouse_sim_id=None))
                    assert game.can_share_bed(boy_child, girl_child) is False
                    assert game.can_share_bed(boy_teen, girl_teen) is False
                    assert game.can_share_bed(boy_child, boy_teen) is True       # same-sex minors -> ALLOWED!
                    assert game.can_share_bed(girl_child, girl_teen2) is True    # same-sex minors -> ALLOWED!
                    assert game.can_share_bed(fake_sim, girl_teen2) is False     # adult + minor -> FORBIDDEN!

                    # Parent bed.in_use == False, only part_0.in_use == True with boy_child sleeping on part_0!
                    p0 = types.SimpleNamespace(id=8011, in_use=True, get_users=lambda sims_only=True: [boy_child])
                    p1 = types.SimpleNamespace(id=8012, in_use=False, get_users=lambda sims_only=True: [])
                    kid_dbl = FakeObj(801, 'bedDouble_Kids', [aff_bed_sleep], in_use=False)
                    kid_dbl.parts = [p0, p1]
                    tgts_g, shared_g = game.free_bed_targets(kid_dbl, sim=girl_child, aff=aff_bed_sleep)
                    assert tgts_g == [] and shared_g is False, (tgts_g, shared_g)

                    # 16. Interrupted FORCED shower / eat / homework MUST resume instead of falsely marking 'done',
                    # and _YAE wall showers must NOT be picked for a Child!
                    st_int_sh = runner.TaskState((1, 3, 10, 'shower', 'require'), 'shower', 0, 'Schedule 1', 'require')
                    st_int_sh.status = 'running'
                    st_int_sh.si = types.SimpleNamespace(has_been_canceled=True)
                    game.need_percent = lambda s, t: 0.45
                    r._handle_shower(fake_sim, st_int_sh, running=[], queued=[], give_up=6)
                    assert st_int_sh.status != 'done', st_int_sh.status

                    st_int_eat = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                    st_int_eat.status = 'running'
                    st_int_eat.ate_consume = True
                    st_int_eat.si = types.SimpleNamespace(has_been_canceled=True)
                    game.motive_percent = lambda info, m: 0.40
                    r._handle_eat_idle(fake_sim, st_int_eat, was_active=True, give_up=6)
                    assert st_int_eat.status == 'pending', st_int_eat.status

                    st_int_hw = runner.TaskState((1, 4, 10, 'homework', 'require'), 'homework', 0, 'Schedule 1', 'require')
                    st_int_hw.status = 'running'
                    st_int_hw.si = types.SimpleNamespace(has_been_canceled=True)
                    r._handle_homework_idle(fake_sim, st_int_hw, was_active=True, give_up=6)
                    assert st_int_hw.status == 'pending', st_int_hw.status

                    # Age-matched shower check: _YAE rejected for child, _CT accepted for child!
                    assert r._shower_aff_valid_for(boy_child, make_aff('shower_takeshower_wall_noprivacy_YAE')) is False
                    assert r._shower_aff_valid_for(boy_child, make_aff('shower_takeshower_wall_privacy_CT')) is True

                    # 17. Urgent toilet during sleep: allowed ONLY when bladder < 15% (< 0.15), blocked at 25%!
                    # Wait for toilet to finish then resume sleep (if in window), or mark done if window passed!
                    r.states[101] = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
                    game.motive_percent = lambda info, m: 0.25 if m == 'motive_Bladder' else 0.50
                    assert autonomy_block.block_reason(make_aff('toilet-use-standing'), fake_sim) is not None
                    game.motive_percent = lambda info, m: 0.10 if m == 'motive_Bladder' else 0.50
                    assert autonomy_block.block_reason(make_aff('toilet-use-standing'), fake_sim) is None
                    toilet_si = types.SimpleNamespace(
                        affordance=make_aff('toilet-use-standing'),
                        context=InteractionContext(fake_sim, InteractionContext.SOURCE_AUTONOMY),
                        visible=True,
                    )
                    fake_sim.si_state = [toilet_si]
                    st_t = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                    assert r._block_others(fake_sim, st_t) is True
                    assert st_t.note == 'using toilet'
                    # Suggest sleep active: same < 15% toilet wake threshold!
                    st_sug_run = runner.TaskState((1, 0, 10, 'sleep', 'suggest'), 'sleep', 0, 'Schedule 1', 'suggest')
                    st_sug_run.status = 'running'
                    r.states[101] = st_sug_run
                    game.motive_percent = lambda info, m: 0.25 if m == 'motive_Bladder' else 0.50
                    assert autonomy_block.block_reason(make_aff('toilet-use-standing'), fake_sim) is not None
                    game.motive_percent = lambda info, m: 0.10 if m == 'motive_Bladder' else 0.50
                    assert autonomy_block.block_reason(make_aff('toilet-use-standing'), fake_sim) is None
                    # Suggest sleep carried over past window AFTER already sleeping & waking for toilet:
                    # marks 'done' (no re-sleep!) even when status transitioned to 'waiting' while on toilet!
                    st_sug_past = runner.TaskState((1, ('carry', 0), 10, 'sleep', 'suggest'), 'sleep', 0, 'Schedule 1', 'suggest')
                    st_sug_past.status = 'waiting'
                    st_sug_past.has_slept = True
                    r._handle_sleep_idle(fake_sim, st_sug_past, was_active=False)
                    assert st_sug_past.status == 'done'
                    fake_sim.si_state = []

                    # Fridge GrabLeftovers must outrank raw plate inside fridge inventory
                    plate_in_fr = FakeObj(901, 'foodSingle_Salad', [make_aff('generic_consume_food')])
                    fr_with_inv = FakeObj(902, 'fridge_Modern', [aff_left])
                    fr_with_inv.inventory_component = [plate_in_fr]
                    game.lot_objects = lambda: [fr_with_inv]
                    ecands = r._eat_candidates(fake_sim, allow_quick=False)
                    assert ecands and ecands[0][5] is aff_left, [c[5].__name__ for c in ecands]

                    # 18. Chained generic_consume_food right after GrabLeftovers is allowed,
                    # AND food already held in hand (carried_objects) MUST outrank fridge_GrabLeftovers!
                    r.states.clear()
                    r.note_eat_grab(101)
                    assert autonomy_block.block_reason(make_aff('generic_consume_food'), fake_sim) is None
                    assert autonomy_block.block_reason(make_aff('fridge_GrabSnackAutonomously'), fake_sim) is not None

                    held_plate = FakeObj(903, 'foodSingle_Held', [make_aff('generic_consume_food')])
                    orig_carried = game.carried_objects
                    try:
                        game.carried_objects = lambda s: [held_plate]
                        ecands_hand = r._eat_candidates(fake_sim, allow_quick=False)
                        assert ecands_hand[0][0] == -1 and ecands_hand[0][4] is held_plate
                    finally:
                        game.carried_objects = orig_carried

                    # 19. Past a FORCED eat window:
                    # (a) carry_over=True (carry key): NEVER grab new leftovers from the fridge!
                    pushed.clear()
                    game.lot_objects = lambda: [fr_with_inv]
                    st_eat_past = runner.TaskState((1, ('carry', 1), 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                    st_eat_past.status = 'running'
                    r._handle_eat_idle(fake_sim, st_eat_past, was_active=True, give_up=6)
                    assert st_eat_past.status == 'done' and pushed == [], (st_eat_past.status, pushed)

                    # (b) carry_over=False: _end_block MUST immediately clear eat_grab grace so consume_food is blocked!
                    r.note_eat_grab(101)
                    st_eat_noc = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                    r._end_block(fake_sim, st_eat_noc)
                    r.states.clear()
                    assert autonomy_block.block_reason(make_aff('generic_consume_food'), fake_sim) is not None
                    r._eat_grab_tick.clear()

                    # 20. Audit regressions:
                    # (a) Saturday overnight require block must NOT inject a fake Sunday 00:00 start when Sunday has suggest
                    sat_raw = [{
                        'id': 6, 'name': 'Sat Overnight', 'enabled': True,
                        'members': [{'id': 101, 'name': 'Test Sim'}],
                        'autonomy': {'sleeping': True},
                        'blocks': [
                            {'task': 'sleep', 'start': '22:00', 'end': '06:00', 'days': ['sat'], 'mode': 'require'},
                            {'task': 'sleep', 'start': '07:00', 'end': '08:00', 'days': ['sun'], 'mode': 'suggest'},
                        ],
                    }]
                    sat_s, sat_e = schedule.parse_schedules(sat_raw)
                    assert not sat_e
                    assert sat_s[0].autonomy_on('sleeping', dow=0, minute=9 * 60) is True  # Sun 09:00 after Sun 07:00 suggest
                    assert sat_s[0].autonomy_on('sleeping', dow=0, minute=6 * 60 + 30) is False  # Sun 06:30 still after Sat 22:00 require

                    # (b) Forced eat never grabs a second plate when nearly full: after a finished (not interrupted) meal
                    #     it is done unless still really hungry (< 30%); an interrupted meal resumes only below 80%.
                    def _eat_after(pct, canceled):
                        st_e = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                        st_e.status = 'running'
                        st_e.ate_consume = True
                        st_e.si = types.SimpleNamespace(has_been_canceled=canceled)
                        game.motive_percent = lambda info, m: pct
                        r._handle_eat_idle(fake_sim, st_e, was_active=True, give_up=6)
                        return st_e.status
                    assert _eat_after(0.65, False) == 'done'
                    assert _eat_after(0.78, False) == 'done'
                    assert _eat_after(0.25, False) == 'pending'
                    assert _eat_after(0.65, True) == 'pending'
                    assert _eat_after(0.85, True) == 'done'

                    # (c) Forced eat does not start when the Sim is already nearly full (>= 80%)
                    st_full = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                    game.motive_percent = lambda info, m: 0.85
                    r._handle_eat_idle(fake_sim, st_full, was_active=False, give_up=6)
                    assert st_full.status == 'skipped', st_full.status

                    # (d) After only a grab step finished, no new food is grabbed while the game starts eating the held food
                    pushed.clear()
                    st_grab = runner.TaskState((1, 1, 10, 'eat', 'require'), 'eat', 0, 'Schedule 1', 'require')
                    st_grab.status = 'running'
                    game.motive_percent = lambda info, m: 0.30
                    r._handle_eat_idle(fake_sim, st_grab, was_active=True, give_up=6)
                    assert st_grab.status == 'pending' and st_grab.note == 'getting ready to eat'
                    r._handle_eat_idle(fake_sim, st_grab, was_active=False, give_up=6)
                    assert pushed == [] and st_grab.note == 'getting ready to eat', (pushed, st_grab.note)
                    r._eat_grab_tick.clear()

                    # (e) Unified forced-priority + <15% baby care rule:
                    # - Caregiver priority: parent (0) > relative (1) > other (2)
                    parent_sim = types.SimpleNamespace(
                        sim_id=810, si_state=[], queue=[],
                        sim_info=types.SimpleNamespace(sim_id=810, household_id=1, age='adult', first_name='Mom', last_name='Sim'),
                    )
                    other_sim = types.SimpleNamespace(
                        sim_id=811, si_state=[], queue=[],
                        sim_info=types.SimpleNamespace(sim_id=811, household_id=1, age='adult', first_name='Roomie', last_name='Sim'),
                    )
                    aff_bottle = make_aff('infant_Feed_Bottle')
                    baby_sim = types.SimpleNamespace(
                        sim_id=812, si_state=[], queue=[],
                        sim_info=types.SimpleNamespace(
                            sim_id=812, household_id=1, age='infant', first_name='Baby', last_name='Sim',
                            genealogy=types.SimpleNamespace(get_parent_sim_ids_gen=lambda: [810]),
                        ),
                        super_affordances=lambda ctx=None: [aff_bottle],
                    )
                    assert game.caregiver_priority(parent_sim, baby_sim) == 0
                    assert game.caregiver_priority(other_sim, baby_sim) == 2

                    orig_inst = game.instanced_sims
                    orig_inf = game.is_infant
                    fake_sim.sim_info.household_id = 1
                    try:
                        game.instanced_sims = lambda: [fake_sim, parent_sim, other_sim, baby_sim]
                        game.is_infant = lambda info: getattr(info, 'age', '') == 'infant'
                        game.is_teen_or_older = lambda info: getattr(info, 'age', '') in ('teen', 'youngadult', 'adult', 'elder')

                        # During ANY forced block (eat / shower / sleep):
                        # Baby Hunger >= 15% (40%) -> forced task has priority (autonomous baby care blocked)
                        game.motive_percent = lambda info, m: 0.40 if m == 'motive_Hunger' else 0.50
                        for tname, idx in (('eat', 1), ('shower', 3), ('sleep', 0)):
                            r.states[101] = runner.TaskState((1, idx, 10, tname, 'require'), tname, 0, 'Schedule 1', 'require')
                            assert autonomy_block.block_reason(aff_bottle, fake_sim, target=baby_sim) is not None, tname

                        # Baby Hunger < 15% (10%) -> ALLOWED even during forced eat / shower / sleep!
                        game.motive_percent = lambda info, m: 0.10 if m == 'motive_Hunger' else 0.50
                        for tname, idx in (('eat', 1), ('shower', 3), ('sleep', 0)):
                            r.states[101] = runner.TaskState((1, idx, 10, tname, 'require'), tname, 0, 'Schedule 1', 'require')
                            assert autonomy_block.block_reason(aff_bottle, fake_sim, target=baby_sim) is None, tname

                        # Outside forced blocks (suggest / free time): NEVER blocked even when baby Hunger is 40%!
                        game.motive_percent = lambda info, m: 0.40 if m == 'motive_Hunger' else 0.50
                        r.states[101] = runner.TaskState((1, 1, 10, 'eat', 'suggest'), 'eat', 0, 'Schedule 1', 'suggest')
                        assert autonomy_block.block_reason(aff_bottle, fake_sim, target=baby_sim) is None

                        # Household emergency dispatch (< 15% hunger during sleep/forced): picks parent over other even if parent isn't in sleep block!
                        game.motive_percent = lambda info, m: 0.10 if m == 'motive_Hunger' else 0.50
                        pushed.clear()
                        r._emergency_feed.clear()
                        st_other_sleep = runner.TaskState((1, 0, 10, 'sleep', 'suggest'), 'sleep', 0, 'Schedule 1', 'suggest')
                        r.states = {811: st_other_sleep}
                        r._dispatch_emergency_baby_feed([(0, 811, other_sim, st_other_sleep)])
                        assert r._emergency_feed.get(812, {}).get('helper_id') == 810, r._emergency_feed
                        assert any(p[1] == 'infant_Feed_Bottle' for p in pushed), pushed
                        r._emergency_feed.clear()
                    finally:
                        game.instanced_sims = orig_inst
                        game.is_infant = orig_inf
                    r.states.clear()

                    # (c) 'sit'/'carry' substring bug: visit/babysit/carry_PickUpSim must NOT be posture_or_routing!
                    assert not classify.is_posture_or_routing('social_Visit_Neighbor')
                    assert not classify.is_posture_or_routing('carry_PickUpSim_Infant')
                    assert classify.is_posture_or_routing('seating_Sit')

                    # (d) Carried-over forced shower marks done once running stops (never starts a brand-new shower)
                    st_sh_carry = runner.TaskState((1, ('carry', 3), 10, 'shower', 'require'), 'shower', 0, 'Schedule 1', 'require')
                    st_sh_carry.status = 'running'
                    r._handle_shower(fake_sim, st_sh_carry, running=[], queued=[], give_up=6)
                    assert st_sh_carry.status == 'done', st_sh_carry.status
                finally:
                    game.motive_percent = orig_motive
            finally:
                game.need_percent = orig_need

            assert autonomy_block.block_reason(make_aff('bathtub_InfantBath_Give'), fake_sim) is None
        finally:
            game.is_child = orig_ch
            game.is_teen_or_older = orig_teen
    finally:
        game.lot_objects, game.inventory_objects, game.is_toddler, game.push = orig_lot, orig_inv, orig_tod, orig_push

    # 21. Better Baby & Toddler Care (baby_care) module tests:
    # - Triggers when any infant/toddler need < 20%
    # - Priority strictly higher than Schedules (claims caregiver so Schedules yields & never blocks)
    # - Pooped -> change diaper first; if Hygiene still < 50% afterwards -> switches to bath
    # - 50% probability to try baby food in usable highchair (falls back to bottle when roll misses or highchair busy/absent)
    from simkit_core import registry
    from simkit_baby_care import care as baby_care, config as bc_cfg
    bc_cfg._cfg = dict(bc_cfg.DEFAULT_CONFIG)
    bc_cfg._mtime = None
    registry.clear_all_claims()

    aff_diaper = make_aff('infant_ChangeDiaper')
    aff_bath = make_aff('bathtub_InfantBath_Give')
    aff_bottle_bc = make_aff('infant_Feed_Bottle')
    aff_try_food = make_aff('highChair_Infant_TryBabyFood')
    aff_cuddle = make_aff('infant_Social_Cuddle')

    bc_parent = types.SimpleNamespace(
        sim_id=910, si_state=[], queue=[],
        sim_info=types.SimpleNamespace(sim_id=910, household_id=1, age='adult', first_name='Mom', last_name='Care'),
    )
    bc_other = types.SimpleNamespace(
        sim_id=911, si_state=[], queue=[],
        sim_info=types.SimpleNamespace(sim_id=911, household_id=1, age='adult', first_name='Guest', last_name='Care'),
    )
    bc_buffs = []
    bc_baby = types.SimpleNamespace(
        sim_id=912, si_state=[], queue=[],
        sim_info=types.SimpleNamespace(
            sim_id=912, household_id=1, age='infant', first_name='Tiny', last_name='Baby',
            genealogy=types.SimpleNamespace(get_parent_sim_ids_gen=lambda: [910]),
            get_buffs=lambda: list(bc_buffs),
        ),
        super_affordances=lambda ctx=None: [aff_diaper, aff_bottle_bc, aff_cuddle],
    )
    bc_tub = types.SimpleNamespace(
        id=950, definition=types.SimpleNamespace(name='bathtub_Modern'),
        in_use=False, super_affordances=lambda ctx=None: [aff_bath],
    )
    bc_highchair = types.SimpleNamespace(
        id=951, definition=types.SimpleNamespace(name='highChair_Infant_Wood'),
        in_use=False, super_affordances=lambda ctx=None: [aff_try_food],
    )

    bc_pushed = []
    bc_motives = {'motive_Hunger': 0.80, 'motive_Hygiene': 0.80, 'motive_Bladder': 0.80,
                  'motive_Energy': 0.80, 'motive_Social': 0.80, 'motive_Fun': 0.80}

    o_inst, o_hh, o_inf, o_tod, o_teen = game.instanced_sims, game.in_active_household, game.is_infant, game.is_toddler, game.is_teen_or_older
    o_lot, o_motive, o_push, o_inuse, o_rand = game.lot_objects, game.motive_percent, game.push, game.in_use, baby_care.random.random
    try:
        game.instanced_sims = lambda: [bc_parent, bc_other, bc_baby]
        game.in_active_household = lambda info: getattr(info, 'household_id', None) == 1
        game.is_infant = lambda info: getattr(info, 'age', '') == 'infant'
        game.is_toddler = lambda info: getattr(info, 'age', '') == 'toddler'
        game.is_teen_or_older = lambda info: getattr(info, 'age', '') in ('teen', 'youngadult', 'adult', 'elder')
        game.lot_objects = lambda: [bc_tub, bc_highchair]
        game.in_use = lambda obj: bool(getattr(obj, 'in_use', False))
        game.motive_percent = lambda info, m: bc_motives.get(m, 0.80) if getattr(info, 'sim_id', None) == 912 else 0.60
        game.push = lambda sim, aff, tgt: (bc_pushed.append((sim.sim_id, aff.__name__, getattr(tgt, 'id', getattr(tgt, 'sim_id', 0)))), True)[1]

        bcr = baby_care.BabyCareRunner()

        # (a) All motives >= 20% and clean diaper -> no dispatch
        bcr.tick()
        assert bc_pushed == [], bc_pushed

        # (b) Social < 20% -> dispatches parent (priority 0) & claims sim with priority=100 > Schedules!
        bc_motives['motive_Social'] = 0.15
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][0] == 910 and bc_pushed[-1][1] == 'infant_Social_Cuddle', bc_pushed
        assert registry.is_sim_claimed(910, min_priority=100, exclude_mod='schedules') is True
        # Schedules MUST yield cleanly to higher-priority baby_care claim!
        st_parent_sleep = runner.TaskState((1, 0, 10, 'sleep', 'require'), 'sleep', 0, 'Schedule 1', 'require')
        r.states[910] = st_parent_sleep
        assert r.in_required_sleep(910) is False
        assert r.in_required_task(910) is None
        assert autonomy_block.block_reason(make_aff('infant_Social_Cuddle'), bc_parent) is None
        r._handle(bc_parent, st_parent_sleep, {})
        assert st_parent_sleep.status == 'waiting' and st_parent_sleep.note == 'caring for baby/toddler'
        r.states.clear()

        # Finish social care -> claim released!
        bc_motives['motive_Social'] = 0.80
        bcr.tick()
        assert registry.is_sim_claimed(910, min_priority=100, exclude_mod='schedules') is False

        # (c) Pooped (dirty diaper buff) -> diaper change first; if Hygiene still < 50% (35%) afterwards -> switches to bath!
        bc_pushed.clear()
        bc_buffs.append('buff_Infant_DirtyDiaper')
        bc_motives['motive_Hygiene'] = 0.35
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][1] == 'infant_ChangeDiaper', bc_pushed
        # Simulate diaper change finished (buff gone, but Hygiene still 35% < 50%)
        bc_buffs.clear()
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][1] == 'bathtub_InfantBath_Give', bc_pushed
        # Simulate bath finished (Hygiene now 90%) -> releases caregiver
        bc_motives['motive_Hygiene'] = 0.90
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed == [] and not registry.is_sim_claimed(910)

        # (d) 50% baby food in usable highchair:
        # Roll < 0.50 with free highchair -> tries baby food in highchair!
        bc_motives['motive_Hunger'] = 0.15
        baby_care.random.random = lambda: 0.30
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][1] == 'highChair_Infant_TryBabyFood', bc_pushed
        # Finish care
        bc_motives['motive_Hunger'] = 0.80
        bcr.tick()

        # Roll >= 0.50 with free highchair -> regular bottle!
        bc_motives['motive_Hunger'] = 0.15
        baby_care.random.random = lambda: 0.75
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][1] == 'infant_Feed_Bottle', bc_pushed
        bc_motives['motive_Hunger'] = 0.80
        bcr.tick()

        # Roll < 0.50 BUT highchair is in_use (not usable) -> falls back to regular bottle!
        bc_highchair.in_use = True
        bc_motives['motive_Hunger'] = 0.15
        baby_care.random.random = lambda: 0.10
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][1] == 'infant_Feed_Bottle', bc_pushed
        bc_motives['motive_Hunger'] = 0.80
        bcr.tick()

        # (e) Per-baby custom caregiver priority overrides default parent > other order!
        bc_cfg._cfg['baby_caregivers'] = {
            '912': {
                'baby_name': 'Tiny Baby',
                'caregivers': [{'id': 911, 'name': 'Guest Care'}, {'id': 910, 'name': 'Mom Care'}],
            }
        }
        bc_motives['motive_Social'] = 0.15
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][0] == 911 and bc_pushed[-1][1] == 'infant_Social_Cuddle', bc_pushed
        bc_motives['motive_Social'] = 0.80
        bcr.tick()

        # (f) Custom per-need threshold: hunger=35% triggers at 30%, while social=20% does NOT trigger at 25%!
        bc_cfg._cfg['need_thresholds'] = {'hunger': 35, 'hygiene': 20, 'bladder': 20, 'energy': 20, 'social': 20, 'fun': 20}
        bc_motives['motive_Social'] = 0.25
        bc_motives['motive_Hunger'] = 0.80
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed == [], bc_pushed
        bc_motives['motive_Hunger'] = 0.30
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][1] == 'infant_Feed_Bottle', bc_pushed

        # (g) One need that cannot be cared for must not block the others: a passed-out toddler (energy 0) who is
        # also hungry. Feeding keeps ending at once with hunger still low -> after 2 tries it is set aside and the
        # toddler is put to bed.
        bcr.stop()
        registry.clear_all_claims()
        bc_cfg._cfg.pop('need_thresholds', None)
        aff_bed_bc = make_aff('toddler_PutToBed')
        bc_baby.super_affordances = lambda ctx=None: [aff_diaper, aff_bottle_bc, aff_cuddle, aff_bed_bc]
        bc_highchair.in_use = True
        bc_motives.update({'motive_Hunger': 0.10, 'motive_Energy': 0.0, 'motive_Social': 0.80, 'motive_Fun': 0.80})
        bcr = baby_care.BabyCareRunner()
        bc_pushed.clear()
        bcr.tick(); bcr.tick(); bcr.tick()
        assert [p[1] for p in bc_pushed] == ['infant_Feed_Bottle', 'infant_Feed_Bottle', 'toddler_PutToBed'], bc_pushed
        # The game refuses feeding outright -> the next need is cared for in the same check
        bcr.stop()
        registry.clear_all_claims()
        bcr = baby_care.BabyCareRunner()
        bc_pushed.clear()
        game.push = lambda sim, aff, tgt: (bc_pushed.append((sim.sim_id, aff.__name__, 0)), aff is not aff_bottle_bc)[1]
        bcr.tick()
        assert bc_pushed[-1][1] == 'toddler_PutToBed', bc_pushed

        # (h) Every need keeps failing (the game refuses all of it): after it is set aside, nothing is tried again
        # until it is due, and each time it fails again it waits longer (no retrying on every check)
        bcr.stop()
        registry.clear_all_claims()
        bcr = baby_care.BabyCareRunner()
        bc_pushed.clear()
        game.push = lambda sim, aff, tgt: (bc_pushed.append((sim.sim_id, aff.__name__, 0)), False)[1]
        tries = []
        for _ in range(40):
            n0 = len(bc_pushed)
            bcr.tick()
            tries.append(len(bc_pushed) - n0)
        assert tries[0] > 0 and tries[1] > 0, tries
        assert sum(1 for t in tries if t) <= 8, tries          # only a few checks out of 40 try anything at all
        st_h = bcr.states[912]
        assert max(st_h.skip_len.values()) >= 20, st_h.skip_len  # waits longer each time
        # the need is met -> the next failure starts over with a short wait
        bc_motives.update({'motive_Hunger': 0.80, 'motive_Energy': 0.80})
        bcr.tick()
        assert st_h.skip_len == {} and st_h.skip_until == {}

        # (i) Asleep in their crib: energy is low while they sleep, but nobody is sent to put them to bed again
        bcr.stop()
        registry.clear_all_claims()
        bcr = baby_care.BabyCareRunner()
        game.push = lambda sim, aff, tgt: (bc_pushed.append((sim.sim_id, aff.__name__, 0)), True)[1]
        crib = types.SimpleNamespace(id=960, definition=types.SimpleNamespace(name='crib_Wooden'))
        sleep_si = types.SimpleNamespace(affordance=make_aff('crib_Sleep'), target=crib)
        bc_baby.si_state = [sleep_si]
        bc_baby.posture_state = types.SimpleNamespace(body=types.SimpleNamespace(target=crib))
        bc_motives['motive_Energy'] = 0.05
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed == [], bc_pushed
        assert baby_care.in_bed(bc_baby)
        # Passed out on the floor (not in a crib or bed) -> still put to bed
        bc_baby.posture_state = types.SimpleNamespace(body=types.SimpleNamespace(target=None))
        bc_baby.si_state = [types.SimpleNamespace(affordance=make_aff('toddler_PassOut_Sleep'), target=None)]
        assert not baby_care.in_bed(bc_baby)
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][1] == 'toddler_PutToBed', bc_pushed
        bc_baby.si_state = []
        del bc_baby.posture_state

        # (j) The player sent someone to the toddler: nobody else is sent to get in their way
        bcr.stop()
        registry.clear_all_claims()
        bcr = baby_care.BabyCareRunner()
        bc_motives['motive_Energy'] = 0.80
        bc_motives['motive_Hunger'] = 0.10
        ordered = types.SimpleNamespace(affordance=make_aff('toddler_Feed_Player'), target=bc_baby, is_user_directed=True)
        bc_other.si_state = [ordered]
        bc_pushed.clear()
        bcr.tick()
        assert bc_pushed == [], bc_pushed
        bc_other.si_state = []                  # their order is done and the toddler is still hungry -> care again
        bcr.tick()
        assert bc_pushed and bc_pushed[-1][1] == 'infant_Feed_Bottle', bc_pushed
        bc_motives['motive_Hunger'] = 0.80

        bcr.stop()
        registry.clear_all_claims()
    finally:
        game.instanced_sims, game.in_active_household, game.is_infant, game.is_toddler, game.is_teen_or_older = o_inst, o_hh, o_inf, o_tod, o_teen
        game.lot_objects, game.motive_percent, game.push, game.in_use, baby_care.random.random = o_lot, o_motive, o_push, o_inuse, o_rand

    # 22. Universal live in-game Mod menu scanner (mod_bridge) tests:
    from simkit_core import mod_bridge
    import services as srv_mod
    if 'sims4' not in sys.modules:
        m_s4 = types.ModuleType('sims4')
        m_s4r = types.ModuleType('sims4.resources')
        m_s4r.Types = types.SimpleNamespace(INTERACTION=2, STATISTIC=1)
        m_s4.resources = m_s4r
        sys.modules['sims4'] = m_s4
        sys.modules['sims4.resources'] = m_s4r
    import sims4.resources as res_mod
    res_mod.Types.INTERACTION = 2

    from interactions.base.super_interaction import SuperInteraction

    class ImmediateSuperInteraction(SuperInteraction):
        pass

    cat_root = types.SimpleNamespace(
        guid64=0x9000000000000001,
        display_name=types.SimpleNamespace(hash=0x11223344),
        parent=None,
        __name__='CustomMod_RootCategory',
    )
    aff_custom_menu = type('CustomMod_SettingsMenu', (ImmediateSuperInteraction,), {
        'guid64': 0x9000000000000002,
        'display_name': types.SimpleNamespace(hash=0x55667788),
        'pie_menu_category': cat_root,
        'allow_user_directed': True,
        'debug': False,
    })
    aff_vanilla_ignore = type('Vanilla_Chat', (SuperInteraction,), {
        'guid64': 12345,
        'display_name': types.SimpleNamespace(hash=0x99AABBCC),
        'pie_menu_category': None,
        'allow_user_directed': True,
        'debug': False,
    })
    aff_debug_ignore = type('CustomMod_DebugOnly', (ImmediateSuperInteraction,), {
        'guid64': 0x9000000000000003,
        'display_name': types.SimpleNamespace(hash=0xAABBCCDD),
        'pie_menu_category': cat_root,
        'allow_user_directed': True,
        'debug': True,
    })

    orig_get_im = getattr(srv_mod, 'get_instance_manager', None)
    orig_mm_path = paths.mod_menus_path
    orig_act_sim = game.active_sim
    orig_push2 = game.push
    import tempfile
    tmp_mm = os.path.join(tempfile.gettempdir(), 'SimKit_mod_menus_test.json')
    invoked_calls = []
    try:
        fake_imgr = types.SimpleNamespace(
            types={1: aff_custom_menu, 2: aff_vanilla_ignore, 3: aff_debug_ignore},
            get=lambda g: aff_custom_menu if g == 0x9000000000000002 else None,
        )
        srv_mod.get_instance_manager = lambda t: fake_imgr if t == res_mod.Types.INTERACTION else (orig_get_im(t) if orig_get_im else None)
        paths.mod_menus_path = lambda: tmp_mm
        game.active_sim = lambda: fake_sim
        game.push = lambda s, a, tgt: (invoked_calls.append((s.sim_id, a.__name__)), True)[1]

        res_scan = mod_bridge.scan_loaded_mod_menus(scan_id='test123')
        assert res_scan['scan_id'] == 'test123'
        assert res_scan['count'] == 1, res_scan
        item0 = res_scan['interactions'][0]
        assert item0['guid64'] == 0x9000000000000002
        assert item0['name_hash'] == 0x55667788
        assert len(item0['cat_chain']) == 1 and item0['cat_chain'][0]['hash'] == 0x11223344
        assert os.path.exists(tmp_mm)

        ok_inv = mod_bridge.invoke_interaction(0x9000000000000002, 'sim')
        assert ok_inv is True and invoked_calls == [(101, 'CustomMod_SettingsMenu')], invoked_calls
    finally:
        if os.path.exists(tmp_mm):
            os.remove(tmp_mm)
        srv_mod.get_instance_manager = orig_get_im
        paths.mod_menus_path = orig_mm_path
        game.active_sim = orig_act_sim
        game.push = orig_push2

    # 23. Carry-over catch-up tasks NEVER emit block-start notifications during other windows:
    from simkit_schedules import runner as sched_runner, autonomy_block, classify as sched_classify, schedule as sched_mod
    from interactions.context import InteractionContext

    r23 = sched_runner.Runner()
    r23.schedules, _ = sched_mod.parse_schedules([{
        'id': 77,
        'name': '常用',
        'enabled': True,
        'members': [{'id': 901, 'name': 'Test Sim'}],
        'autonomy': {'cooking': False, 'eating': False, 'sleeping': False, 'showering': True, 'homework': True},
        'blocks': [
            {'task': 'homework', 'start': '17:00', 'end': '18:00', 'mode': 'suggest', 'carry_over': True},
            {'task': 'eat', 'start': '18:00', 'end': '19:30', 'mode': 'suggest', 'carry_over': True},
        ],
    }])
    r23._sched_by_id = {s.id: s for s in r23.schedules}
    r23.any_autonomy_limits = True
    notified_23 = []
    r23._notify_start = lambda sname, task: notified_23.append((sname, task))
    sim23 = types.SimpleNamespace(
        sim_id=901,
        sim_info=types.SimpleNamespace(sim_id=901, first_name='Test', last_name='Sim', household_id=1, age=types.SimpleNamespace(name='YOUNGADULT')),
        si_state=[],
        queue=[],
    )
    o_inst23 = game.instanced_sims
    o_handle23 = r23._handle
    o_wd23 = r23._watchdog
    o_sq23 = r23._stale_queue_watchdog
    o_bs23 = autonomy_block.backstop
    o_ts23 = getattr(srv_mod, 'time_service', None)
    o_cfg_chg = sched_runner.config.has_disk_changed
    try:
        game.instanced_sims = lambda: [sim23]
        r23._handle = lambda s, st, cfg: None
        r23._watchdog = lambda s, st: None
        r23._stale_queue_watchdog = lambda: None
        autonomy_block.backstop = lambda sims: None
        sched_runner.config.has_disk_changed = lambda: False

        def set_time(h, m):
            sn = types.SimpleNamespace(hour=lambda: h, minute=lambda: m, day=lambda: 0, absolute_days=lambda: 5)
            srv_mod.time_service = lambda: types.SimpleNamespace(sim_now=sn)

        # Loading the game in the middle of a block (17:30, first tick) does NOT announce it
        set_time(17, 30)
        r23.tick()
        assert notified_23 == [], notified_23

        # Fresh day: 16:59 -> nothing; 17:00 -> homework announced exactly at its start time
        r23._last_clock = None
        r23.states.clear()
        r23._finished.clear()
        r23._carry.clear()
        set_time(16, 59)
        r23.tick()
        assert notified_23 == [], notified_23
        set_time(17, 0)
        r23.tick()
        assert notified_23 == [('常用', 'homework')], notified_23
        set_time(17, 30)
        r23.tick()
        assert notified_23 == [('常用', 'homework')], notified_23

        # 18:00 -> homework carried over, eat starts -> announced ONCE at 18:00 even though nobody is eating yet
        set_time(17, 59)
        r23.tick()
        set_time(18, 0)
        r23.tick()
        assert notified_23 == [('常用', 'homework'), ('常用', 'eat')], notified_23
        set_time(18, 5)
        r23.tick()
        assert notified_23 == [('常用', 'homework'), ('常用', 'eat')], notified_23

        # 18:21 -> Sim finishes eating -> next tick picks up carried-over homework -> MUST NOT notify homework again!
        r23.states[901].status = 'done'
        set_time(18, 21)
        r23.tick()
        assert r23.states[901].task == 'homework' and r23._is_carry_key(r23.states[901].key)
        assert notified_23 == [('常用', 'homework'), ('常用', 'eat')], 'carry-over fired spurious notification: ' + str(notified_23)

        # Nobody from the schedule on the lot -> no notifications for it
        game.instanced_sims = lambda: []
        r23._last_clock = None
        set_time(16, 59)
        r23.tick()
        notified_23.clear()
        r23._notified.clear()
        set_time(17, 0)
        r23.tick()
        assert notified_23 == [], notified_23
    finally:
        game.instanced_sims = o_inst23
        r23._handle = o_handle23
        r23._watchdog = o_wd23
        r23._stale_queue_watchdog = o_sq23
        autonomy_block.backstop = o_bs23
        srv_mod.time_service = o_ts23
        sched_runner.config.has_disk_changed = o_cfg_chg

    # 24. Manual cooking handoff (all phases allowed; autonomous cook & quick meals strictly blocked;
    #     SOURCE_SCRIPT cooking continuations never cancelled by forced blocks):
    old_runner_fn = autonomy_block._runner
    autonomy_block._runner = lambda: r23
    autonomy_block.clear_cache()
    try:
        aff_player_cook = type('fridge_Cook', (), {})
        aff_stove_phase = type('stove_FryingPan_Cook', (), {})
        aff_oven_phase = type('oven_Bake_Cake', (), {})
        aff_auto_cook = type('fridge_CookAutonomously', (), {})
        aff_auto_snack = type('fridge_GrabSnackAutonomously', (), {})
        aff_quick_yogurt = type('fridge_QuickMeal_Yogurt', (), {})

        # Before player clicks Cook, autonomous cooking & quick meals are blocked
        assert autonomy_block.block_reason(aff_auto_cook, sim23) is not None
        assert autonomy_block.block_reason(aff_auto_snack, sim23) is not None
        assert autonomy_block.block_reason(aff_quick_yogurt, sim23) is not None

        # Player clicks Fridge -> Cook (SOURCE_PIE_MENU): _check_autonomy records note_player_cook
        pie_ctx = types.SimpleNamespace(sim=sim23, source=InteractionContext.SOURCE_PIE_MENU)
        assert autonomy_block._check_autonomy(aff_player_cook, None, pie_ctx) is None
        assert r23.player_cook_recent(901, window=45) is True

        # Subsequent multi-phase cooking steps (stove / oven) are allowed even with SOURCE_AUTONOMY
        assert autonomy_block.block_reason(aff_stove_phase, sim23) is None
        assert autonomy_block.block_reason(aff_oven_phase, sim23) is None

        # Even right after manual cook, autonomous cook & quick meals / yogurt remain strictly BLOCKED!
        assert autonomy_block.block_reason(aff_auto_cook, sim23) is not None
        assert autonomy_block.block_reason(aff_auto_snack, sim23) is not None
        assert autonomy_block.block_reason(aff_quick_yogurt, sim23) is not None

        # A Sim already cooking on their own when cooking gets turned off finishes the dish: the next step the
        # game pushes (a continuation) is not refused, otherwise the dish is left half made with a stuck progress
        # bar. Starting to cook, or picking an unfinished dish back up on their own, is still blocked.
        saved_pc = dict(r23._player_cook)
        r23._player_cook.clear()
        auto_next = types.SimpleNamespace(sim=sim23, source=InteractionContext.SOURCE_AUTONOMY, continuation_id=55)
        auto_new = types.SimpleNamespace(sim=sim23, source=InteractionContext.SOURCE_AUTONOMY, continuation_id=None)
        assert autonomy_block._check_autonomy(aff_oven_phase, None, auto_next) is None
        assert autonomy_block._check_autonomy(aff_oven_phase, None, auto_new) is not None
        assert autonomy_block._check_autonomy(aff_auto_cook, None, auto_next) is not None
        assert autonomy_block._check_autonomy(aff_quick_yogurt, None, auto_next) is not None
        r23._player_cook.update(saved_pc)

        # During a forced schedule block, SOURCE_SCRIPT cooking continuation is protected by _player_others
        st_req_shower = sched_runner.TaskState((77, 3, 5, 'shower', 'require'), 'shower', 1, '常用', 'require')
        si_phase2 = types.SimpleNamespace(
            affordance=aff_stove_phase,
            context=types.SimpleNamespace(source=InteractionContext.SOURCE_SCRIPT),
            is_user_directed=False,
            visible=True,
            crafting_process=object(),
        )
        sim23.si_state = [si_phase2]
        assert r23._player_others(sim23, st_req_shower) == [si_phase2]
        assert r23._block_others(sim23, st_req_shower) is True
        assert st_req_shower.note == 'following your order'
    finally:
        autonomy_block._runner = old_runner_fn
        autonomy_block.clear_cache()

    # 25. Required sleep + urgent bladder < 15%:
    #     - Bladder 50% cannot wake up for toilet
    #     - Bladder 10% wakes up and starts toilet trip (actively pushed if autonomy hasn't queued yet)
    #     - Once on the toilet (Toilet_Use_Action), rising bladder (45%, 95%) is NEVER cancelled mid-pee
    #     - After finishing toilet (100%), immediately resumes sleep
    r25 = sched_runner.Runner()
    r25.schedules, _ = sched_mod.parse_schedules([{
        'id': 88,
        'name': '常用',
        'enabled': True,
        'members': [{'id': 902, 'name': 'Sleep Sim'}],
        'autonomy': {'sleeping': False},
        'blocks': [{'task': 'sleep', 'start': '00:00', 'end': '06:30', 'mode': 'require', 'carry_over': False}],
    }])
    r25._sched_by_id = {s.id: s for s in r25.schedules}
    r25.any_autonomy_limits = True
    st25 = sched_runner.TaskState((88, 0, 5, 'sleep', 'require'), 'sleep', 1, '常用', 'require')
    st25.status = 'running'
    st25.has_slept = True
    r25.states[902] = st25
    sim25 = types.SimpleNamespace(
        sim_id=902,
        sim_info=types.SimpleNamespace(sim_id=902, first_name='Sleep', last_name='Sim', household_id=1, age=types.SimpleNamespace(name='CHILD')),
        si_state=[],
        queue=[],
    )
    aff_toilet_sit = type('toilet-use-sitting', (), {})
    aff_toilet_act = type('Toilet_Use_Action', (), {})
    fake_toilet = types.SimpleNamespace(id=5555)
    old_r25 = autonomy_block._runner
    o_motive25 = game.motive_percent
    o_need25 = game.need_percent
    o_lot25 = game.lot_objects
    o_affs25 = game.object_affordances
    o_inuse25 = game.in_use
    o_dist25 = game.distance
    o_push25 = r25._push
    o_start_sleep25 = r25._start_sleep
    bladder_val = [0.50]
    pushed_25 = []
    slept_25 = []
    try:
        autonomy_block._runner = lambda: r25
        autonomy_block.clear_cache()
        game.motive_percent = lambda si, m: bladder_val[0] if m == 'motive_Bladder' else 0.40
        game.need_percent = lambda s, task: 0.40
        game.lot_objects = lambda: [fake_toilet]
        game.object_affordances = lambda obj, ctx: [aff_toilet_sit] if obj is fake_toilet else []
        game.in_use = lambda obj: False
        game.distance = lambda a, b: 1.0
        r25._push = lambda s, a, o: (pushed_25.append(a.__name__), True)[1]
        r25._start_sleep = lambda s, st: slept_25.append(s.sim_id)

        # Bladder 50%: blocked from starting toilet during required sleep
        assert autonomy_block.block_reason(aff_toilet_sit, sim25) is not None

        # Bladder drops to 10%: allowed; waking up pushes toilet and marks toilet_trip
        bladder_val[0] = 0.10
        assert autonomy_block.block_reason(aff_toilet_sit, sim25) is None

        # Sim wakes up before autonomy queued toilet -> _handle_sleep_idle pushes toilet, NOT another bed!
        r25._handle_sleep_idle(sim25, st25, was_active=True)
        assert r25.in_toilet_trip(902) is True
        assert pushed_25 == ['toilet-use-sitting'], pushed_25
        assert slept_25 == [], slept_25
        assert st25.note == 'using toilet'

        # While sitting on Toilet_Use_Action, bladder rises to 45% and 95% -> NEVER cancelled by backstop!
        si_toilet = types.SimpleNamespace(affordance=aff_toilet_act, context=types.SimpleNamespace(source=InteractionContext.SOURCE_AUTONOMY), visible=True)
        bladder_val[0] = 0.45
        assert autonomy_block.block_reason(aff_toilet_act, sim25, instance=si_toilet) is None
        bladder_val[0] = 0.95
        assert autonomy_block.block_reason(aff_toilet_act, sim25, instance=si_toilet) is None

        # Finished peeing (bladder 100%, no toilet SI) -> clears toilet_trip and goes back to sleep!
        bladder_val[0] = 1.0
        sim25.si_state = []
        r25._handle_sleep_idle(sim25, st25, was_active=False)
        assert r25.in_toilet_trip(902) is False
        assert slept_25 == [902], slept_25

        # A pressing need goes before any task, whatever the mode, and catching up on a missed one included
        from simkit_schedules import runner as rm25
        saved_n = {k: getattr(game, k) for k in ('sim_interactions', 'cancel', 'is_infant', 'is_toddler', 'was_user_canceled')}
        needs = {}
        on_sim = []
        done_n = []
        try:
            game.motive_percent = lambda info, m: needs.get({'motive_Bladder': 'bladder', 'motive_Hunger': 'eat'}.get(m), 0.5)
            game.need_percent = lambda s, t: needs.get(t, 0.5)
            game.sim_interactions = lambda s: list(on_sim)
            game.is_infant = game.is_toddler = lambda info: False
            game.was_user_canceled = lambda si: False
            game.cancel = lambda si, reason, as_user=False: done_n.append('cancel')
            r25._push = lambda s, a, o: (done_n.append(a.__name__), True)[1]
            r25._push_eat_candidate = lambda s: (done_n.append('food'), True)[1]
            r25._start_eat = lambda s, st, g: done_n.append('meal')
            r25._sleep_candidates = lambda s: [(0, 0, 0, 0, fake_toilet, fake_toilet, type('bed_Sleep', (), {}))]

            def go(task, mode, carry=False, st=None, **low):
                needs.clear()
                needs.update(low)
                del done_n[:]
                r25._toilet_trip.clear()
                r25._eat_budget = 4
                if st is None:
                    key = (1, ('carry', 0) if carry else 0, 5, task, mode)
                    st = rm25.TaskState(key, task, 0, 'S', mode)
                    r25._tick_no += 100
                r25.states[902] = st
                r25._handle(sim25, st, {})
                return st

            toilet = 'toilet-use-sitting'
            for mode in ('suggest', 'require'):
                go('eat', mode, bladder=0.2)
                assert done_n == [toilet], (mode, done_n)
                go('eat', mode)
                assert done_n == ['meal'], (mode, done_n)
                # Woken by the bladder while hungry too: the toilet, not food
                go('sleep', mode, bladder=0.2, eat=0.2)
                assert done_n == [toilet], (mode, done_n)
                go('sleep', mode, eat=0.1)
                assert done_n == ['food'], (mode, done_n)
                go('eat', mode, sleep=0.1)
                assert done_n == ['bed_Sleep'], (mode, done_n)
                go('eat', mode, sleep=0.1, eat=0.05)            # hungrier than tired
                assert done_n == ['meal'], (mode, done_n)
            go('eat', 'suggest', carry=True, bladder=0.2)
            assert done_n == [toilet], done_n
            # Already on the way to the toilet: left alone; afterwards the meal starts
            st_n = go('eat', 'require', bladder=0.2)
            on_sim.append((types.SimpleNamespace(affordance=aff_toilet_sit, target=fake_toilet), True))
            go('eat', 'require', st=st_n, bladder=0.6)
            assert done_n == [] and st_n.status == 'waiting', done_n
            del on_sim[:]
            go('eat', 'require', st=st_n, bladder=0.9)
            assert done_n == ['meal'], done_n
            # A toilet that keeps refusing them does not hold the meal up for ever
            st_n = go('eat', 'require', bladder=0.2)
            for _ in range(3):
                go('eat', 'require', st=st_n, bladder=0.2)
            assert done_n == ['meal'], done_n
            # Nor does having no toilet at all
            game.lot_objects = lambda: []
            st_n = go('eat', 'require', bladder=0.2)
            assert done_n == [] and st_n.note == 'waiting for toilet'
            r25._tick_no += rm25.TEND_WAIT_TICKS + 1
            go('eat', 'require', st=st_n, bladder=0.2)
            assert done_n == ['meal'], done_n
        finally:
            for k, v in saved_n.items():
                setattr(game, k, v)
    finally:
        autonomy_block._runner = old_r25
        autonomy_block.clear_cache()
        game.motive_percent = o_motive25
        game.need_percent = o_need25
        game.lot_objects = o_lot25
        game.object_affordances = o_affs25
        game.in_use = o_inuse25
        game.distance = o_dist25
        r25._push = o_push25
        r25._start_sleep = o_start_sleep25

    # 26. Live UiDialog / UiObjectPicker Mirroring (dialog_mirror) tests:
    from simkit_core import dialog_mirror

    orig_dlg_path = paths.dialog_path
    tmp_dlg = os.path.join(tempfile.gettempdir(), 'SimKit_dialog_test.json')

    class _FakePbField:
        def __init__(self, name):
            self.name = name

    class _FakePbMsg:
        def __init__(self, items):
            self._items = items
        def ListFields(self):
            return [(_FakePbField(k), v) for k, v in self._items.items()]

    class _FakeLoc:
        def __init__(self, h, tokens=()):
            self.hash = h
            self.tokens = tokens

    class _FakeRow:
        def __init__(self, oid, nh, dh, selected=False, enabled=True):
            self.option_id = oid
            self.name = _FakeLoc(nh)
            self.row_description = _FakeLoc(dh)
            self.is_selected = selected
            self.is_enable = enabled

    class _FakeNotificationDialog:
        def build_msg(self):
            return _FakePbMsg({'text': _FakeLoc(0x99990001)})

    class _FakeTextInputDialog:
        def __init__(self, on_done):
            self._on_done = on_done
            self.inputs_received = {}
            self.responded_with = None
            self.text_inputs = {'val': True}
        def build_msg(self):
            return _FakePbMsg({
                'title': _FakeLoc(0x22220001),
                'text_input': [_FakePbMsg({'text_input_name': 'val', 'title': _FakeLoc(0x22220002), 'max_value': 100})],
                'choice_responses': [
                    _FakePbMsg({'choice_id': 1, 'text': _FakeLoc(0x22220003)}),
                    _FakePbMsg({'choice_id': 2, 'text': _FakeLoc(0x22220004)}),
                ],
            })
        def on_text_input(self, name, val):
            self.inputs_received[name] = val
        def respond(self, rid):
            self.responded_with = rid
            if self._on_done:
                self._on_done(rid, self.inputs_received)

    class _FakePickerDialog:
        def __init__(self, rows, on_done):
            self.picker_rows = rows
            self.max_selectable = 1
            self.min_selectable = 1
            self.picked = None
            self._on_done = on_done
        def build_msg(self):
            return _FakePbMsg({'title': _FakeLoc(0x11110001), 'text': _FakeLoc(0x11110002)})
        def pick_results(self, picked_results):
            self.picked = list(picked_results)
        def respond(self, rid):
            if self._on_done:
                self._on_done(rid, self.picked)

    try:
        paths.dialog_path = lambda: tmp_dlg
        # Outside a session, nothing is captured
        assert dialog_mirror.capture(_FakePickerDialog([], None)) is False

        # Start a session -> picker captured -> user selects row 1 -> opens sub-menu text_input -> user submits '42'
        sub_done = []
        sub_dlg = _FakeTextInputDialog(lambda rid, inps: sub_done.append((rid, dict(inps))))
        picker_done = []

        def _on_picker(rid, picked):
            picker_done.append((rid, picked))
            dialog_mirror.capture(sub_dlg)

        p_dlg = _FakePickerDialog([
            _FakeRow(10, 0xAAAA0001, 0xBBBB0001, selected=False),
            _FakeRow(20, 0xAAAA0002, 0xBBBB0002, selected=True),
        ], _on_picker)

        dialog_mirror.begin_session('sess1', 0x9000000000000002)
        assert dialog_mirror.capture(p_dlg) is True
        # Notifications are NOT swallowed, but recorded in notes
        assert dialog_mirror.capture(_FakeNotificationDialog()) is False

        with open(tmp_dlg, 'r', encoding='utf-8') as f:
            snap_d = json.load(f)
        assert snap_d['state'] == 'dialog' and snap_d['dialog']['kind'] == 'picker', snap_d
        assert len(snap_d['dialog']['rows']) == 2 and snap_d['dialog']['rows'][1]['selected'] is True
        assert len(snap_d['notes']) == 1 and snap_d['notes'][0]['h'] == 0x99990001

        seq1 = snap_d['seq']
        assert dialog_mirror.respond('sess1', seq1, picks=[1]) is True
        assert picker_done == [(dialog_mirror.ok_id(), [20])], picker_done

        # Sub-dialog (text_input) should now be active!
        with open(tmp_dlg, 'r', encoding='utf-8') as f:
            snap_d2 = json.load(f)
        assert snap_d2['state'] == 'dialog' and snap_d2['dialog']['kind'] == 'text_input', snap_d2
        seq2 = snap_d2['seq']
        assert dialog_mirror.respond('sess1', seq2, button=1, inputs={'val': '42'}) is True
        assert sub_done == [(1, {'val': '42'})], sub_done

        # Close session cleanly
        dialog_mirror.close('sess1')
        assert dialog_mirror.session_active() is False
    finally:
        dialog_mirror._session = None
        paths.dialog_path = orig_dlg_path
        if os.path.exists(tmp_dlg):
            os.remove(tmp_dlg)

    # 27. Scanner filtering: drops conditional failing interactions & unattached internal picker actions:
    class _FakeAop:
        def __init__(self, ok):
            self._ok = ok
        def test(self, ctx):
            return self._ok

    aff_good_settings = type('MyMod_Main_Settings_Menu', (ImmediateSuperInteraction,), {
        'guid64': 0x9000000000000010,
        'display_name': types.SimpleNamespace(hash=0x10101010),
        'pie_menu_category': cat_root,
        'allow_user_directed': True,
        'debug': False,
        'potential_interactions': classmethod(lambda cls, tgt, ctx: [_FakeAop(True)]),
    })
    aff_cond_fail = type('MyMod_Conditional_Burglar', (ImmediateSuperInteraction,), {
        'guid64': 0x9000000000000011,
        'display_name': types.SimpleNamespace(hash=0x10101011),
        'pie_menu_category': cat_root,
        'allow_user_directed': True,
        'debug': False,
        'potential_interactions': classmethod(lambda cls, tgt, ctx: [_FakeAop(False)]),
    })
    aff_internal_picker = type('MyMod_Settings_FromPicker_Internal', (ImmediateSuperInteraction,), {
        'guid64': 0x9000000000000012,
        'display_name': types.SimpleNamespace(hash=0x10101012),
        'pie_menu_category': cat_root,
        'allow_user_directed': True,
        'debug': False,
        'potential_interactions': classmethod(lambda cls, tgt, ctx: [_FakeAop(True)]),
    })
    aff_unattached = type('MyMod_Unattached_Ground_Action', (ImmediateSuperInteraction,), {
        'guid64': 0x9000000000000013,
        'display_name': types.SimpleNamespace(hash=0x10101013),
        'pie_menu_category': cat_root,
        'allow_user_directed': True,
        'debug': False,
        'potential_interactions': classmethod(lambda cls, tgt, ctx: [_FakeAop(True)]),
    })

    orig_obj_affs27 = game.object_affordances
    orig_lot27 = game.lot_objects
    try:
        fake_imgr27 = types.SimpleNamespace(
            types={1: aff_good_settings, 2: aff_cond_fail, 3: aff_internal_picker, 4: aff_unattached},
        )
        srv_mod.get_instance_manager = lambda t: fake_imgr27 if t == res_mod.Types.INTERACTION else (orig_get_im(t) if orig_get_im else None)
        paths.mod_menus_path = lambda: tmp_mm
        game.active_sim = lambda: fake_sim
        game.lot_objects = lambda: []
        game.object_affordances = lambda obj, ctx: [aff_good_settings, aff_cond_fail, aff_internal_picker]

        res27 = mod_bridge.scan_loaded_mod_menus(scan_id='filt27')
        assert res27['count'] == 1, res27
        assert res27['interactions'][0]['guid64'] == 0x9000000000000010
        assert res27['interactions'][0]['settings_like'] is True
    finally:
        if os.path.exists(tmp_mm):
            os.remove(tmp_mm)
        srv_mod.get_instance_manager = orig_get_im
        paths.mod_menus_path = orig_mm_path
        game.active_sim = orig_act_sim
        game.object_affordances = orig_obj_affs27
        game.lot_objects = orig_lot27

    # 28. v1.0.1 fixes: bed ownership, no waking/switching, cancel on any task interaction, wake-up after
    #     window-only forced sleep, hot pot / oden blocked, university homework urgency.
    from simkit_schedules import runner as r28m, autonomy_block as ab28, classify as cl28
    r28 = r28m.Runner()
    r28.classifier = cl28.Classifier(config.KEYWORDS)
    saved28 = {k: getattr(game, k) for k in (
        'instanced_sims', 'lot_objects', 'push', 'need_percent', 'motive_percent', 'is_toddler', 'is_infant',
        'is_child', 'can_share_bed', 'cancel', 'is_user_directed')}
    o_univ28 = r28m.university.university_courses
    o_ab_runner = ab28._runner
    try:
        def mk_sim(i, age='adult'):
            return types.SimpleNamespace(
                sim_id=i, si_state=[], queue=[], inventory_component=[],
                position=types.SimpleNamespace(__sub__=lambda s, o: types.SimpleNamespace(magnitude=lambda: 1.0)),
                sim_info=types.SimpleNamespace(sim_id=i, household_id=1, age=types.SimpleNamespace(name=age.upper()),
                                               first_name='S{}'.format(i), last_name='Sim'))
        sa, sb = mk_sim(1001), mk_sim(1002)
        aff_bs = make_aff('bed_Sleep')
        bed1 = FakeObj(2001, 'bedSingle_One', [aff_bs])
        bed2 = FakeObj(2002, 'bedSingle_Two', [aff_bs])
        game.instanced_sims = lambda: [sa, sb]
        game.lot_objects = lambda: [bed1, bed2]
        game.need_percent = lambda s, t: 0.2
        game.motive_percent = lambda info, m: 0.6
        game.is_toddler = lambda info: False
        game.is_infant = lambda info: False
        game.is_child = lambda info: False
        game.can_share_bed = lambda a, b: False
        pushed28 = []
        game.push = lambda sim, aff, obj: (pushed28.append((sim.sim_id, obj.id)), True)[1]

        # Sim A fell asleep in bed1 -> owns it for the block
        st_a = r28m.TaskState((9, 0, 10, 'sleep', 'suggest'), 'sleep', 0, 'S', 'suggest')
        r28.states[1001] = st_a
        sleep_si = types.SimpleNamespace(affordance=aff_bs, target=bed1)
        r28._remember_bed(st_a, sleep_si)
        assert st_a.bed_id == 2001
        # A gets up for the toilet: B (waiting for a bed) must NOT take bed1, gets bed2
        st_a.status = 'waiting'
        st_b = r28m.TaskState((9, 0, 10, 'sleep', 'suggest'), 'sleep', 1, 'S', 'suggest')
        r28.states[1002] = st_b
        r28._start_sleep(sb, st_b)
        assert pushed28[-1] == (1002, 2002), pushed28
        # Autonomy may not put anyone else into A's bed either
        ab28._runner = lambda: r28
        auto_ctx = types.SimpleNamespace(sim=sb, source=1)
        assert ab28._check_autonomy(aff_bs, bed1, auto_ctx) is not None
        # A comes back: goes to their OWN bed again (never switches), even though bed2 is closer in the list
        game.lot_objects = lambda: [bed2, bed1]
        st_b.target_id = None
        r28.states.pop(1002)
        r28._start_sleep(sa, st_a)
        assert pushed28[-1] == (1001, 2001), pushed28
        # If someone else is lying in A's bed, A waits for it instead of switching
        bed1.in_use = True
        st_a.status = 'pending'
        r28._start_sleep(sa, st_a)
        assert st_a.note == 'waiting for own bed' and pushed28[-1] == (1001, 2001)
        bed1.in_use = False
        # A is definitely done sleeping -> bed1 is free for others again
        st_a.status = 'done'
        assert r28.bed_owner(2001) is None
        assert ab28._check_autonomy(aff_bs, bed1, auto_ctx) is None

        # Never pushed into a bed someone is lying in, even when no interaction reports it (posture only)
        sc = mk_sim(1003)
        sc.posture_state = types.SimpleNamespace(body=types.SimpleNamespace(target=bed2))
        game.instanced_sims = lambda: [sa, sb, sc]
        assert [getattr(u, 'sim_id', None) for u in saved28['instanced_sims'] and game.bed_users(bed2)] == [1003]

        # Bunk bed: in the game it is two stacked single beds, each its own object with its own parts (edge to
        # sit on [0], spot to lie in [1]; a part has its owner's id). A sleeps in the top bunk; B (who may NOT share
        # a bed with A) is sent to the bottom bed as a whole object - never to the top bunk's other part.
        from simkit_schedules import beds as beds28
        game.can_share_bed = lambda a, b: False
        top = FakeObj(2101, 'bedSingle_BunkBed_Top_GP10RETbeams', [aff_bs])
        bottom = FakeObj(2102, 'bedSingle_EP14CF', [aff_bs])
        top_sit = types.SimpleNamespace(id=2101, in_use=False, part_owner=top, get_users=lambda sims_only=True: [],
                                        supports_affordance=lambda aff: True)
        top_lie = types.SimpleNamespace(id=2101, in_use=True, part_owner=top, get_users=lambda sims_only=True: [sa],
                                        supports_affordance=lambda aff: True)
        top.parts = [top_sit, top_lie]
        bot_sit = types.SimpleNamespace(id=2102, in_use=False, part_owner=bottom, get_users=lambda sims_only=True: [],
                                        supports_affordance=lambda aff: True)
        bot_lie = types.SimpleNamespace(id=2102, in_use=False, part_owner=bottom, get_users=lambda sims_only=True: [],
                                        supports_affordance=lambda aff: True)
        bottom.parts = [bot_sit, bot_lie]
        sa.posture_state = types.SimpleNamespace(body=types.SimpleNamespace(target=top_lie))
        game.instanced_sims = lambda: [sa, sb]
        game.lot_objects = lambda: [top, bottom]
        assert beds28.bed_units(top) == [top] and beds28.bed_unit(top_sit) is top and beds28.bed_unit(bot_lie) is bottom
        st_a = r28m.TaskState((9, 0, 10, 'sleep', 'suggest'), 'sleep', 0, 'S', 'suggest')
        st_b = r28m.TaskState((9, 0, 10, 'sleep', 'suggest'), 'sleep', 1, 'S', 'suggest')
        r28.states = {1001: st_a, 1002: st_b}
        r28._remember_bed(st_a, types.SimpleNamespace(affordance=aff_bs, target=top_lie, sim=sa))
        assert st_a.bed_id == 2101, st_a.bed_id
        del pushed28[:]
        r28._start_sleep(sb, st_b)
        assert pushed28 == [(1002, 2102)], pushed28           # the bottom bed, never the top bunk's sit part
        assert ab28._check_autonomy(aff_bs, bot_lie, types.SimpleNamespace(sim=sb, source=1)) is None   # not blocked
        assert ab28._check_autonomy(aff_bs, top_sit, types.SimpleNamespace(sim=sb, source=1)) is not None  # A's bunk
        r28._remember_bed(st_b, types.SimpleNamespace(affordance=aff_bs, target=bot_lie, sim=sb))
        assert st_b.bed_id == 2102 and r28.bed_owner(2101) == 1001 and r28.bed_owner(2102) == 1002
        assert r28._bed_exists(2102) and not r28._bed_exists(2101 + 999)
        del sa.posture_state
        r28.states = {}

        # Just finished on the toilet (still sitting on it / standing up from it): sleep is not pushed in front
        # of getting up; once they are off the toilet it is.
        toilet = FakeObj(2201, 'object_toiletA_01', [])
        st_t = r28m.TaskState((9, 0, 10, 'sleep', 'suggest'), 'sleep', 0, 'S', 'suggest')
        r28.states = {1001: st_t}
        game.lot_objects = lambda: [bed1]
        posture_ctx = types.SimpleNamespace(source=game.InteractionContext.SOURCE_POSTURE_GRAPH)
        sa.si_state = [types.SimpleNamespace(affordance=make_aff('generic_ToiletSit'), target=toilet, context=posture_ctx)]
        sa.queue = [types.SimpleNamespace(affordance=make_aff('sim-stand'), target=toilet)]
        del pushed28[:]
        r28._handle(sa, st_t, {})
        assert pushed28 == [] and st_t.note == 'using toilet', (pushed28, st_t.status, st_t.note)
        sa.si_state = []
        sa.queue = []
        r28._handle(sa, st_t, {})
        assert pushed28 == [(1001, 2001)], (pushed28, st_t.status, st_t.note)
        r28.states = {}

        # Player cancels the climb/sleep chain on a bunk bed: cancel seen on a later interaction still counts
        game.instanced_sims = lambda: [sa]
        st_bunk = r28m.TaskState((9, 0, 10, 'sleep', 'suggest'), 'sleep', 0, 'S', 'suggest')
        r28.states = {1001: st_bunk}
        class FakeSI:  # real interactions can be weak-referenced; SimpleNamespace cannot
            def __init__(self, aff):
                self.affordance = aff
                self.user_canceled = False
        si_first = FakeSI(make_aff('bunkBed_Sleep'))
        si_second = FakeSI(make_aff('bunkBed_Sleep_Top'))
        sa.si_state = [si_first, si_second]
        r28._handle(sa, st_bunk, {})
        assert st_bunk.si is si_first
        si_second.user_canceled = True
        sa.si_state = [si_first]
        pushed28.clear()
        r28._handle(sa, st_bunk, {})
        assert st_bunk.status == 'cancelled' and pushed28 == [], (st_bunk.status, pushed28)

        # Suggested sleep ends: only the sleep this module queued is dropped; a bed interaction the player queued
        # themselves (e.g. cuddle in bed) stays.
        ended = []
        game.cancel = lambda si, reason, as_user=False: ended.append(si)
        st_sg = r28m.TaskState((9, 0, 10, 'sleep', 'suggest'), 'sleep', 0, 'S', 'suggest')
        class QSI:
            def __init__(self, target):
                self.affordance = aff_bs
                self.target = target

        mine = QSI(bed1)
        players = QSI(bed2)
        r28._mark_pushed(mine)
        sa.si_state = []
        sa.queue = [mine, players]
        r28._end_block(sa, st_sg)
        assert ended == [mine], ended
        sa.queue = []

        # Forced, window-only sleep: after the window the Sim is woken, and the cancel is retried as the player's
        cancels = []
        game.cancel = lambda si, reason, as_user=False: cancels.append(as_user)
        game.is_user_directed = lambda si: False
        st_fs = r28m.TaskState((9, 0, 10, 'sleep', 'require'), 'sleep', 0, 'S', 'require')
        still_asleep = types.SimpleNamespace(affordance=aff_bs, target=bed1)
        sa.si_state = [still_asleep]
        r28.states = {}
        r28._end_block(sa, st_fs)
        assert cancels == [False]
        r28._tick_no += 1
        r28._wake_watchdog()
        assert cancels == [False, False]
        r28._tick_no += 1
        r28._wake_watchdog()
        assert cancels == [False, False, True]
        sa.si_state = []
        r28._wake_watchdog()
        assert 1001 not in r28._wake

        # Hot pot / oden: making it is cooking (blocked when cooking autonomy is off), eating it is not
        assert 'cook' in ab28.categories(make_aff('HotPot_Cook'))
        assert 'cook' in ab28.categories(make_aff('Oden_Make'))
        assert 'cook' not in ab28.categories(make_aff('hotpot_GrabServing'))

        # Cooking autonomy off: regular meals, pancakes, pizza, hot pot and oden started by the Sim are all cooking,
        # and an autonomous start is never let through as "the player is cooking" (whatever its tuning name)
        m_craft = types.ModuleType('crafting')
        m_ci = types.ModuleType('crafting.crafting_interactions')

        class StartCraftingMixin:
            pass

        class StartCraftingAutonomouslySuperInteraction(StartCraftingMixin):
            pass
        m_ci.StartCraftingMixin = StartCraftingMixin
        m_ci.StartCraftingAutonomouslySuperInteraction = StartCraftingAutonomouslySuperInteraction
        saved_mods = {k: sys.modules.get(k) for k in ('crafting', 'crafting.crafting_interactions')}
        sys.modules['crafting'] = m_craft
        sys.modules['crafting.crafting_interactions'] = m_ci
        try:
            def auto_cook(name, recipe):
                rec = types.SimpleNamespace(__name__=recipe, recipe_tags=())
                return type(name, (StartCraftingAutonomouslySuperInteraction,), {'recipes': (rec,)})
            starts = [auto_cook('fridge_Cook_Group', 'recipe_Food_MacAndCheese'),
                      auto_cook('fridge_Cook_Pancakes', 'recipe_Food_Pancakes'),
                      auto_cook('pizzaOven_Start', 'recipe_Food_Pizza_Cheese'),
                      auto_cook('hotPotTable_Start', 'recipe_HotPot_Spicy'),
                      auto_cook('odenPot_Start', 'recipe_Oden_Classic')]
            sim_c = mk_sim(1009)
            for aff_c in starts:
                assert 'cook' in ab28.categories(aff_c), aff_c.__name__
                r28.note_player_cook(1009)          # the player just cooked something
                assert not ab28._player_cooking_handoff_active(sim_c, aff_c), aff_c.__name__
            # Another mod's food made at the fridge, with names that say nothing: still cooking when they start it
            odd = auto_cook('Somebody_Make_Autonomous', 'Somebody_Sandwich')
            fridge_c = FakeObj(3100, 'object_fridge1x1_Test', [])
            assert 'cook' not in ab28.categories(odd)
            assert 'cook' in ab28._categories_on(odd, fridge_c)
            assert 'cook' not in ab28._categories_on(odd, FakeObj(3101, 'object_easel_Test', []))
            assert 'cook' not in ab28._categories_on(make_aff('fridge_Upgrade'), fridge_c)
            sched_c = types.SimpleNamespace(enabled=True, name='S', autonomy_on=lambda kind, dow=None, minute=None: kind != 'cooking')
            lim, sfor = r28.any_autonomy_limits, r28.schedules_for
            r28.any_autonomy_limits, r28.schedules_for = True, lambda s: [sched_c]
            try:
                assert ab28.block_reason(odd, sim_c, target=fridge_c)
                si_c = types.SimpleNamespace(affordance=odd, target=fridge_c)
                assert ab28.block_reason(odd, sim_c, instance=si_c)
                r28.schedules_for = lambda s: []
                assert ab28.block_reason(odd, sim_c, target=fridge_c) is None
                ab28._log_fridge(sim_c, odd, fridge_c)
                assert (1009, 'Somebody_Make_Autonomous', 'fridge') in ab28._logged_food
            finally:
                r28.any_autonomy_limits, r28.schedules_for = lim, sfor
            # a player's own cooking step right after picking a recipe is still allowed
            assert ab28._player_cooking_handoff_active(sim_c, make_aff('stove_Cook_Pancakes'))
        finally:
            for k, v in saved_mods.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

        # University: homework of the class that meets soonest comes first
        aff_hw = make_aff('homework_DoHomework')
        hw_art = FakeObj(3001, 'univHomework_ArtHistory', [aff_hw])
        hw_bio = FakeObj(3002, 'univHomework_Biology', [aff_hw])
        game.lot_objects = lambda: [hw_art, hw_bio]
        r28m.university.university_courses = lambda info: [({'art', 'history'}, 600, False), ({'biology'}, 120, False)]
        sa.sim_info.age = types.SimpleNamespace(name='YOUNGADULT')
        order = [c[1].id for c in r28._homework_candidates(sa)]
        assert order == [3002, 3001], order
        # Homework already finished for the sooner class -> the other class comes first
        r28m.university.university_courses = lambda info: [({'art', 'history'}, 600, False), ({'biology'}, 120, True)]
        order = [c[1].id for c in r28._homework_candidates(sa)]
        assert order == [3001, 3002], order
    finally:
        r28m.university.university_courses = o_univ28
        for k, v in saved28.items():
            setattr(game, k, v)
        ab28._runner = o_ab_runner

    # 28c. Watchdog: a Sim still walking to its task is not "stuck" (no cancel + re-push to another bed);
    #      a Sim standing still with the same queue for STUCK_TICKS still gets unstuck.
    from simkit_schedules import runner as r28c
    rc = r28c.Runner()
    saved28c = {k: getattr(game, k) for k in ('sim_interactions', 'cancel')}
    o_tsis = rc._task_sis
    o_pushed = rc._is_pushed
    try:
        q_si = types.SimpleNamespace(affordance=make_aff('bed_Sleep'))
        cancelled28c = []
        chat_si = types.SimpleNamespace(affordance=make_aff('sim_Chat'))
        game.sim_interactions = lambda sim: [(chat_si, True), (q_si, False)]
        game.cancel = lambda si, reason='': (cancelled28c.append(si), True)[1]
        rc._task_sis = lambda sim, st: ([], [q_si])
        rc._is_pushed = lambda si: True
        walker = types.SimpleNamespace(sim_id=7001, level=0, position=types.SimpleNamespace(x=0.0, y=0.0, z=0.0),
                                       sim_info=types.SimpleNamespace(sim_id=7001, first_name='W', last_name='K'))
        st_w = r28c.TaskState((22, 0, 6, 'sleep', 'force'), 'sleep', 0, 'W', 'force')
        st_w.status = 'pushed'
        for i in range(r28c.STUCK_TICKS * 3):
            walker.position = types.SimpleNamespace(x=i * 1.0, y=0.0, z=0.0)
            rc._watchdog(walker, st_w)
        assert not cancelled28c and st_w.status == 'pushed', (cancelled28c, st_w.status)
        for i in range(r28c.STUCK_TICKS + 1):
            rc._watchdog(walker, st_w)
        # The conversation that kept the queued task from starting is ended too
        assert cancelled28c == [q_si, chat_si] and st_w.status == 'pending', (cancelled28c, st_w.status)
        cancelled28c.remove(chat_si)
        # Stuck again on the same task: the next unstuck waits twice as long
        st_w.status = 'pushed'
        for i in range(r28c.STUCK_TICKS + 1):
            rc._watchdog(walker, st_w)
        assert cancelled28c == [q_si] and st_w.status == 'pushed', (cancelled28c, st_w.status)
        for i in range(r28c.STUCK_TICKS):
            rc._watchdog(walker, st_w)
        assert cancelled28c == [q_si, q_si, chat_si] and st_w.status == 'pending', (cancelled28c, st_w.status)
    finally:
        rc._task_sis = o_tsis
        rc._is_pushed = o_pushed
        for k, v in saved28c.items():
            setattr(game, k, v)

    # 28b. 要求市民在餐桌吃饭: only seats at a dining table get the bonus, never a lone dining chair; off -> original tuning
    from simkit_schedules import eat_table as et28
    m_post = types.ModuleType('postures')

    class PrefTag:
        DINING_TABLE = 'tag_dining_table'
        SEATING_DINING = 'tag_seating_dining'
    m_post.PostureTransitionTargetPreferenceTag = PrefTag
    saved_post = sys.modules.get('postures')
    sys.modules['postures'] = m_post
    try:
        EatCls = type('generic_consume_food', (), {'posture_target_preference': {'tag_sofa': 5}})
        et28._classes = [EatCls]
        et28._orig.clear()
        et28.apply(True)
        assert dict(EatCls.posture_target_preference) == {'tag_sofa': 5, 'tag_dining_table': 999}, EatCls.posture_target_preference
        et28.apply(False)
        assert dict(EatCls.posture_target_preference) == {'tag_sofa': 5}
    finally:
        et28._classes = None
        et28._orig.clear()
        if saved_post is None:
            sys.modules.pop('postures', None)
        else:
            sys.modules['postures'] = saved_post

    # 29. Finish Homework Faster: extra progress = (speed - 1) x the game's own progress, only while doing homework
    from simkit_homework_faster import speed as hwf, config as hwf_cfg
    assert hwf_cfg.clamp_speed(0) == 1.0 and hwf_cfg.clamp_speed(12) == 10.0 and hwf_cfg.clamp_speed(9.7) == 9.5
    assert hwf_cfg.clamp_speed('2.3') == 2.5 and hwf_cfg.clamp_speed(2.2) == 2.0 and hwf_cfg.clamp_speed('x') == 1.0

    class HwStat:
        def __init__(self, tname, v):
            self.stat_type = type(tname, (), {})
            self.v = v

        def get_value(self):
            return self.v

    class HwTracker:
        def __init__(self, stats):
            self.stats = stats

        def __iter__(self):
            return iter(self.stats)

        def add_value(self, stype, amt):
            for st in self.stats:
                if st.stat_type is stype:
                    st.v = min(100.0, st.v + amt)

    prog = HwStat('statistic_Homework_Progress', 10.0)
    other = HwStat('commodity_Dirtiness', 5.0)
    HwObj = type('object_Homework_Child', (), {})
    hw_obj = HwObj()
    hw_obj.id = 4001
    hw_obj.statistic_tracker = HwTracker([prog, other])
    hw_obj.commodity_tracker = None
    hw_sim = types.SimpleNamespace(sim_id=77, sim_info=types.SimpleNamespace(first_name='K', last_name='Id'))
    hw_si = types.SimpleNamespace(affordance=make_aff('homework_DoHomework'), target=hw_obj)
    saved29 = {k: getattr(game, k) for k in ('instanced_sims', 'sim_interactions', 'carried_objects', 'inventory_objects')}
    try:
        doing = {'on': True}
        game.instanced_sims = lambda: [hw_sim]
        game.sim_interactions = lambda sim: [(hw_si, True)] if doing['on'] else []
        game.carried_objects = lambda sim: []
        game.inventory_objects = lambda sim: []
        r29 = hwf.HomeworkFasterRunner()
        hwf_cfg._cfg = {'speed': 3.0}
        r29.tick()                      # first look: baseline only
        assert prog.v == 10.0
        prog.v += 2.0; other.v += 1.0   # the game adds 2 progress in one minute
        r29.tick()
        assert abs(prog.v - 16.0) < 1e-9, prog.v   # +2 from the game, +4 extra at 3x
        assert other.v == 6.0           # unrelated statistics are never touched
        prog.v += 2.0
        r29.tick()
        assert abs(prog.v - 22.0) < 1e-9, prog.v   # our own extra is not boosted again
        # Not doing homework -> no extra progress, and a fresh baseline when they start again
        doing['on'] = False
        prog.v += 5.0
        r29.tick()
        assert prog.v == 27.0
        doing['on'] = True
        r29.tick()
        assert prog.v == 27.0
        # 1x changes nothing
        hwf_cfg._cfg = {'speed': 1.0}
        prog.v += 2.0
        r29.tick()
        assert prog.v == 29.0
        # Never past the maximum
        hwf_cfg._cfg = {'speed': 5.0}
        prog.v = 95.0
        r29.tick()
        prog.v += 3.0
        r29.tick()
        assert prog.v == 100.0

        # 29b. The game keeps homework progress on the Sim's school / university course statistic: speed it up too
        hw_obj.statistic_tracker = HwTracker([])
        course_stat = HwStat('statistic_GradeSchool_Homework', 20.0)
        perf_stat = HwStat('statistic_GradeSchool_Grade', 50.0)
        course_tr = HwTracker([course_stat, perf_stat])
        metrics = [types.SimpleNamespace(statistic=course_stat.stat_type), types.SimpleNamespace(statistic=perf_stat.stat_type)]
        school = types.SimpleNamespace(current_level_tuning=types.SimpleNamespace(
            performance_metrics=types.SimpleNamespace(statistic_metrics=metrics)))
        stats_by_type = {course_stat.stat_type: course_stat, perf_stat.stat_type: perf_stat}
        hw_info = types.SimpleNamespace(
            sim_id=77, first_name='K', last_name='Id',
            career_tracker=types.SimpleNamespace(careers={1: school}),
            degree_tracker=types.SimpleNamespace(get_career_course_slots=lambda: [school]),   # same career twice -> once
            get_statistic=lambda t, add=False: stats_by_type.get(t),
            get_tracker=lambda t: course_tr)
        hw_sim.sim_info = hw_info
        assert [x[2] for x in hwf.sim_homework_stats(hw_info)] == [course_stat.stat_type]
        r29b = hwf.HomeworkFasterRunner()
        hwf_cfg._cfg = {'speed': 2.0}
        r29b.tick()
        course_stat.v += 3.0; perf_stat.v += 1.0
        r29b.tick()
        assert abs(course_stat.v - 26.0) < 1e-9, course_stat.v   # +3 game, +3 extra at 2x
        assert perf_stat.v == 51.0                                 # grade is not homework: untouched
        doing['on'] = False
        course_stat.v += 3.0
        r29b.tick()
        assert course_stat.v == 29.0                               # only while doing homework

        # 29c. Prefer a matching desk and chair for plain homework; special-prop homework is left alone
        from simkit_homework_faster import desk as hwd

        class Pos:
            def __init__(self, x):
                self.x = x

            def __sub__(self, o):
                return types.SimpleNamespace(magnitude=lambda: abs(self.x - o.x))

        def lot_obj(tname, defname, x, level=0):
            o = type(tname, (), {})()
            o.definition = types.SimpleNamespace(name=defname)
            o.position = Pos(x)
            o.level = level
            return o

        desk1 = lot_obj('object_Desk', 'deskModern', 0.0)
        chair1 = lot_obj('object_Chair', 'chairDesk_office', 0.8)
        chair_far = lot_obj('object_Chair', 'chairDining', 6.0)
        arm = lot_obj('object_Chair', 'chairLiving_armchair', 0.5)
        chair_up = lot_obj('object_Chair', 'chairDesk_office', 0.4, level=1)
        sofa = lot_obj('object_Sofa', 'sofaModern', 0.3)
        assert hwd.desk_sets([desk1, chair1, chair_far, arm, chair_up, sofa]) == [chair1, desk1]
        assert hwd.desk_sets([chair1, chair_far]) == []

        class PrefSI:
            def __init__(self, aff, target):
                self.affordance = make_aff(aff)
                self.target = target
                self.pref = set()

            def add_preferred_objects(self, objs):
                self.pref |= set(objs)

        saved29c = game.lot_objects
        game.lot_objects = lambda: [desk1, chair1, chair_far, sofa]
        try:
            hwf_cfg._cfg = {'speed': 1.0, 'prefer_desk': True}
            si_ok = PrefSI('homework_DoHomework', hw_obj)
            assert hwd.apply(si_ok) and si_ok.pref == {desk1, chair1}
            project = type('object_SchoolProject_Volcano', (), {})()
            for si_no in (PrefSI('homework_DoHomework_Project', hw_obj),     # special prop in the name
                          PrefSI('homework_DoHomework', project),            # target is not the homework item
                          PrefSI('computer_Homework_TermPaper', object()),   # done on the computer
                          PrefSI('sit_Sofa', hw_obj)):                       # not homework
                assert not hwd.apply(si_no) and si_no.pref == set()
            hwf_cfg._cfg = {'speed': 1.0, 'prefer_desk': False}             # setting off
            si_off = PrefSI('homework_DoHomework', hw_obj)
            assert not hwd.apply(si_off) and si_off.pref == set()
            hwf_cfg._cfg = {'speed': 1.0, 'prefer_desk': True}
            game.lot_objects = lambda: [chair_far, sofa]                     # no desk set on the lot: game chooses
            si_none = PrefSI('homework_DoHomework', hw_obj)
            assert not hwd.apply(si_none) and si_none.pref == set()
            # Only the game's homework interactions are hooked, never every interaction in the game
            class BaseSI:
                def __init__(self, target):
                    self.target = target
                    self.pref = set()

                def add_preferred_objects(self, objs):
                    self.pref |= set(objs)
            hw_cls = type('homework_DoHomework', (BaseSI,), {})
            hw_cls.affordance = hw_cls
            chat_cls = type('social_Chat', (BaseSI,), {})
            chat_cls.affordance = chat_cls
            assert hwd.install([hw_cls, chat_cls]) == 1
            assert hwd.install([hw_cls, chat_cls]) == 0                       # already hooked: not twice
            assert '__init__' not in chat_cls.__dict__ and '__init__' in hw_cls.__dict__
            game.lot_objects = lambda: [desk1, chair1, chair_far, sofa]
            assert hw_cls(hw_obj).pref == {desk1, chair1}
            assert chat_cls(hw_obj).pref == set()
        finally:
            game.lot_objects = saved29c
    finally:
        for k, v in saved29.items():
            setattr(game, k, v)

    # 30. 挚爱 (devoted): pair parsing, who may romance whom, devotion only rises, the object's answer
    for pkg_name in ('simkit_devoted', 'simkit_ww_relationship'):
        pk = types.ModuleType(pkg_name)
        pk.__path__ = [os.path.join(PROJ, 'modules', pkg_name.replace('simkit_', ''), pkg_name)]
        sys.modules[pkg_name] = pk
    from simkit_devoted import config as dv_cfg, rel as dv_rel, block as dv_block, devotion as dv
    pairs30 = dv_cfg.parse_pairs([
        {'devoted': {'id': 1, 'name': 'A'}, 'object': {'id': 2, 'name': 'B'}},
        {'devoted': {'id': 1, 'name': 'A'}, 'object': {'id': 3, 'name': 'C'}},   # second pair for the same Sim
        {'devoted': {'id': 4, 'name': 'D'}, 'object': {'id': 4, 'name': 'D'}},   # with themself
        {'devoted': {'id': 'x'}, 'object': {'id': 5}},                           # broken
        {'devoted': {'id': '6', 'name': 'F'}, 'object': {'id': 2, 'name': 'B'}},
    ])
    assert [(d['id'], o['id']) for d, o in pairs30] == [(1, 2), (6, 2)], pairs30
    dv_cfg._cfg = {'pairs_parsed': pairs30}
    assert dv_block.forbidden_pair(1, 3) and dv_block.forbidden_pair(3, 1)      # devoted Sim with someone else
    assert not dv_block.forbidden_pair(1, 2) and not dv_block.forbidden_pair(2, 1)
    assert not dv_block.forbidden_pair(2, 9)                                     # the object may love anyone
    assert dv_block.forbidden_pair(1, 6)                                         # two devoted Sims, other objects
    saved30 = {k: getattr(game, k) for k in ('is_teen_or_older', 'sim_name')}
    try:
        game.is_teen_or_older = lambda info: True
        game.sim_name = lambda info: 'x'
        mk = lambda sid: types.SimpleNamespace(sim_id=sid, sim_info=object())
        assert dv_block.block_reason(make_aff('social_Romance_Kiss'), mk(1), mk(3))
        assert dv_block.block_reason(make_aff('social_Romance_Kiss'), mk(1), mk(2)) is None
        assert dv_block.block_reason(make_aff('social_Friendly_Chat'), mk(1), mk(3)) is None
        assert dv_block.block_reason(make_aff('ww_sex_start_Vaginal'), mk(3), mk(1))
        # Someone else checking out the devoted Sim (1), and the object (2) being jealous over that; 1 may be jealous over 2
        assert dv_block.block_reason(make_aff('mixer_Social_Attraction_CheckOut'), mk(3), mk(1))
        assert dv_block.block_reason(make_aff('reaction_JealousyAggregate'), mk(2), mk(1))
        assert dv_block.block_reason(make_aff('reaction_JealousyAggregate'), mk(1), mk(2)) is None
        assert dv_block.block_reason(make_aff('reaction_JealousyAggregate'), mk(2), mk(3)) is None
        # Joining: 1 is devoted to 2; 3 and 4 are at it on a bed. Whoever takes part counts, whatever the target is
        saved_j = {k: getattr(game, k) for k in ('instanced_sims', 'sim_interactions')}
        try:
            NS = types.SimpleNamespace
            s1, s2, s3 = mk(1), mk(2), mk(3)
            bed30 = NS(part_owner=None)
            busy = {}
            game.instanced_sims = lambda: [s1, s2, s3]
            game.sim_interactions = lambda sim: busy.get(sim.sim_id, [])
            gate = lambda sim, si: dv_block._queue_gate(lambda q, i: 'queued', NS(sim=sim), si)
            woo = lambda name, target, **k: NS(affordance=make_aff(name), target=target, **k)
            J = 'TURBODRIVER:WickedWhims_Something_Join'
            assert gate(s1, woo('[Join]bed_WooHoo', bed30)) == 'queued'
            assert not gate(s1, woo('[Join]bed_WooHoo', bed30, join_interaction=NS(sim=s3)))
            assert not gate(s1, woo(J, s3)) and not gate(s3, woo(J, s1))
            busy[3] = [(woo('bed_WooHoo', NS(part_owner=bed30)), True)]
            assert not gate(s1, woo('[Join]bed_WooHoo', bed30))              # 3 is already there
            busy.clear()
            assert gate(s1, woo(J, s2)) == 'queued'
            busy[2] = [(woo('bed_WooHoo', s3), True)]
            assert not gate(s1, woo(J, s2))                                 # their partner, but together with 3
            assert gate(s2, woo(J, s3)) == 'queued'                         # 2 is free to
            assert gate(s1, woo('sim_Chat', s3)) == 'queued'
        finally:
            for k, v in saved_j.items():
                setattr(game, k, v)
        game.is_teen_or_older = lambda info: False
        assert dv_block.block_reason(make_aff('social_Romance_Kiss'), mk(1), mk(3)) is None
    finally:
        for k, v in saved30.items():
            setattr(game, k, v)
    assert dv.object_accepts_chance(50, 50) == 0.5
    assert dv.object_accepts_chance(100, -100) == 0.95 and dv.object_accepts_chance(-100, 100) == 0.05
    assert abs(dv.object_accepts_chance(80, 40) - 0.7) < 1e-9

    shared = {'f': 20.0, 'r': 30.0}
    saved_rel = {k: getattr(dv_rel, k) for k in ('scores', 'romantic_partner_ids', 'sim_info', 'end_romance',
                                                   'add_buff', 'in_active_household', 'pregnancy_partner_id')}
    try:
        di30 = types.SimpleNamespace(sim_id=1, first_name='S1', last_name='')
        oi30 = types.SimpleNamespace(sim_id=2, first_name='S2', last_name='')
        ex30 = types.SimpleNamespace(sim_id=7, first_name='S7', last_name='')
        partners = {1: {7}, 2: set()}
        ended, buffs = [], []

        def fake_end(a, b, reset):
            ended.append((a.sim_id, b.sim_id, reset))
            partners[a.sim_id].discard(b.sim_id)
            partners.setdefault(b.sim_id, set()).discard(a.sim_id)
            return a.sim_id == 1 and b.sim_id == 7      # Sim 1 was married to Sim 7
        dv_rel.scores = lambda info, other: (shared['f'], shared['r'])
        dv_rel.romantic_partner_ids = lambda info: set(partners.get(info.sim_id, set()))
        dv_rel.sim_info = lambda sid: {1: di30, 2: oi30, 7: ex30, 8: types.SimpleNamespace(sim_id=8, first_name='S8', last_name='')}.get(sid)
        dv_rel.end_romance = fake_end
        dv_rel.add_buff = lambda info, words: buffs.append(words)
        dv_rel.in_active_household = lambda info: False
        dv_rel.pregnancy_partner_id = lambda info: None
        r30 = dv.DevotedRunner()
        r30._notify = lambda text: None
        st = {}
        r30._setup(st, di30, oi30)
        assert ended == [(1, 7, True)]                           # left the spouse, relationship reset to zero
        assert dv_rel.GUILT_BUFF in buffs and dv_rel.SAD_BUFF in buffs
        assert st['devotion'] == 30.0
        shared['r'] = 40.0; shared['f'] = 30.0                   # +10 romance, +10 friendship
        r30._update_devotion(st, di30, oi30)
        assert abs(st['devotion'] - 45.0) < 1e-9, st['devotion']
        shared['r'] = 0.0; shared['f'] = -50.0                   # shared values fall: devotion never does
        r30._update_devotion(st, di30, oi30)
        assert abs(st['devotion'] - 45.0) < 1e-9
        shared['r'] = 10.0
        r30._update_devotion(st, di30, oi30)
        assert abs(st['devotion'] - 55.0) < 1e-9
        shared['r'] = 500.0
        r30._update_devotion(st, di30, oi30)
        assert st['devotion'] == 100.0
        # Breakups while devoted: a new partner of the devoted Sim is dropped and reset
        partners[1].add(8); ended[:] = []
        r30._keep_faithful(di30, oi30)
        assert ended == [(1, 8, True)]
        # The object takes a new partner -> jealousy, then a plea 120 minutes later
        partners[2] = {8}; buffs[:] = []
        saved_game = {k: getattr(game, k) for k in ('instanced_sims', 'sim_name')}
        game.instanced_sims = lambda: []
        game.sim_name = lambda info: str(info.sim_id)
        try:
            r30._watch_object(st, di30, oi30, 1000)
            assert dv_rel.JEALOUS_BUFF in buffs and len(st['urges']) == 1 and st['urges'][0]['due'] == 1120
            r30._watch_object(st, di30, oi30, 1010)              # same event is not counted twice
            assert len(st['urges']) == 1
            r30._run_urges(st, di30, oi30, 1100)                 # not yet
            assert st['urges'][0]['count'] == 0
            dv.random.random = lambda: 0.99                      # refuses (chance is 50%)
            dv._now_minutes = lambda: 1120
            r30._run_urges(st, di30, oi30, 1120)
            assert st['urges'][0]['count'] == 1 and st['urges'][0]['due'] == 1120 + 1440
            ended[:] = []
            dv.random.random = lambda: 0.0                       # agrees
            r30._run_urges(st, di30, oi30, 1120 + 1440)
            assert ended == [(2, 8, False)] and st['urges'] == []
        finally:
            for k, v in saved_game.items():
                setattr(game, k, v)
            import random as _random
            dv.random = _random
    finally:
        for k, v in saved_rel.items():
            setattr(dv_rel, k, v)

    def devoted_110():
        # 30a2. Jealousy no longer takes romance; proposing at 100; meeting a rival; always accepting
        from simkit_devoted import social as dv_soc
        saved_s = {k: getattr(dv_soc, k) for k in ('fight', 'stop_fight', 'propose')}
        saved_g = {k: getattr(game, k) for k in ('instanced_sims', 'sim_name', 'sim_interactions', 'distance', 'room_id')}
        saved_r = {k: getattr(dv_rel, k) for k in ('scores', 'set_romance', 'is_jealous', 'romantic_partner_ids', 'add_buff',
                                                   'notify_from', 'ask_yes_no')}
        saved_state, saved_rnd = dv_cfg.save_state, dv.random
        try:
            info = {i: types.SimpleNamespace(sim_id=i) for i in (1, 2, 8)}
            sims = {i: types.SimpleNamespace(sim_id=i, sim_info=info[i]) for i in info}
            game.sim_name = lambda i: 'S{}'.format(i.sim_id)
            w = {'rom': 60.0, 'jealous': True, 'partners': {1: {2}, 2: {1, 8}}, 'dist': 3.0}
            dv_rel.scores = lambda a, b: (50.0, w['rom'])
            dv_rel.set_romance = lambda a, b, v: w.__setitem__('rom', v)
            dv_rel.is_jealous = lambda a: w['jealous']
            dv_rel.romantic_partner_ids = lambda a: set(w['partners'].get(a.sim_id, ()))
            r = dv.DevotedRunner()
            st = {'rom': 60.0, 'fri': 50.0, 'devotion': 50.0}
            r._hold_romance(st, info[1], info[2], 1000)
            w['rom'] = 0.0
            r._hold_romance(st, info[1], info[2], 1002)
            r._update_devotion(st, info[1], info[2])
            assert w['rom'] == 60.0 and st['devotion'] == 50.0            # back, and no devotion gained from it
            w['rom'], w['jealous'] = 40.0, False
            r._hold_romance(st, info[1], info[2], 1004)
            assert w['rom'] == 40.0                                       # not jealous: falls as in the base game
            st['rom'], st['jealous_at'] = 40.0, 1004
            w['rom'] = 10.0
            r._hold_romance(st, info[1], info[2], 1100)
            assert w['rom'] == 40.0                                       # still shortly after the last thing seen
            w['partners'], w['rom'] = {1: set(), 2: {8}}, 0.0
            r._hold_romance(st, info[1], info[2], 1102)
            assert w['rom'] == 0.0                                        # they broke up

            game.instanced_sims = lambda: list(sims.values())
            game.sim_interactions = lambda s: []
            game.distance = lambda a, b: w['dist']
            game.room_id = lambda o: None
            asked1, wed, said = [], [], []
            r._notify = said.append
            saved_m = {k: getattr(dv_rel, k) for k in ('spouse_id', 'can_marry', 'leave_others', 'engaged')}
            saved_now = dv._now_minutes
            try:
                w['spouse'], w['can'] = None, False
                dv_rel.spouse_id = lambda a: w['spouse']
                dv_rel.can_marry = lambda a, b: w['can']
                w['engaged'], w['now'] = False, 1442
                dv._now_minutes = lambda: w['now']
                dv_rel.engaged = lambda a, b: w['engaged']
                dv_rel.leave_others = lambda a, b: [(b, info[8], True)]
                dv_soc.propose = lambda a, b: wed.append('propose') or 1
                dv_rel.ask_yes_no = lambda o, t, text, ok, no, cb: asked1.append((text, cb)) or True
                st = {'devotion': 100.0, 'propose_from': 0}
                r._maybe_propose(st, info[1], info[2], 0)
                assert not asked1                                     # under age or family
                w['can'], st['devotion'] = True, 99.0
                r._maybe_propose(st, info[1], info[2], 0)
                assert not asked1
                st['devotion'] = 100.0
                r._maybe_propose(st, info[1], info[2], 2)
                r._maybe_propose(st, info[1], info[2], 1000)
                assert len(asked1) == 1 and asked1[0][0] == 'S1 向 S2 求婚，要答应吗？'
                asked1[0][1](False)
                assert not wed
                r._maybe_propose(st, info[1], info[2], 1442 + 28 * 1440)
                assert len(asked1) == 1 and st['refused_at'] == 1442
                w['now'] = 1442 + 30 * 1440
                r._maybe_propose(st, info[1], info[2], w['now'])      # turned down: again a month later
                asked1[1][1](True)
                assert wed == ['propose'] and said == ['S2 和 S8 离婚了。']
                r._maybe_propose(st, info[1], info[2], 44650)          # still on their knee
                assert wed == ['propose']
                r._maybe_propose(st, info[1], info[2], 44702)          # interrupted: again
                assert wed == ['propose'] * 2 and len(asked1) == 2
                for t in range(44800, 46000, 100):
                    if 'accepted' in st:
                        r._maybe_propose(st, info[1], info[2], t)
                assert len(wed) == 6 and 'accepted' not in st         # not for ever
                # Engaged or married: that is all, no ceremony and no more proposals
                for key, value in (('engaged', True), ('spouse', 2)):
                    w['engaged'], w['spouse'] = False, None
                    w[key] = value
                    st['accepted'], st['wedding'] = {'tries': 1, 'next': 0}, {'tries': 1, 'next': 0}
                    r._maybe_propose(st, info[1], info[2], 90000)
                    assert len(asked1) == 2 and len(wed) == 6 and 'accepted' not in st and 'wedding' not in st
                # A save from an earlier version: the next day, once both are free
                w['spouse'], w['engaged'] = None, False
                st = {'devotion': 100.0, 'setup_done': True}
                r._maybe_propose(st, info[1], info[2], 600)
                r._maybe_propose(st, info[1], info[2], 1438)
                assert len(asked1) == 2
                busy = types.SimpleNamespace(affordance=make_aff('toilet_use'), is_user_directed=False, visible=True)
                game.sim_interactions = lambda s: [(busy, True)]
                r._maybe_propose(st, info[1], info[2], 1440)
                busy.affordance, busy.is_user_directed = make_aff('book_read'), True
                r._maybe_propose(st, info[1], info[2], 1442)
                assert len(asked1) == 2
                busy.is_user_directed = False
                r._maybe_propose(st, info[1], info[2], 1444)
                assert len(asked1) == 3
                game.sim_interactions = lambda s: []
                st = {'devotion': 60.0, 'setup_done': True}
                r._maybe_propose(st, info[1], info[2], 600)
                st['devotion'] = 100.0
                r._maybe_propose(st, info[1], info[2], 700)           # reached 100 under this version: at once
                assert len(asked1) == 4
            finally:
                dv._now_minutes = saved_now
                for k, v in saved_m.items():
                    setattr(dv_rel, k, v)

            w['partners'] = {1: {2}, 2: {1, 8}}
            rolls, fights, asked, buffs2, notes, stopped = [], [], [], [], [], []
            dv.random = types.SimpleNamespace(random=lambda: rolls.append(1) or w['roll'])
            dv_soc.fight = lambda a, b: fights.append((a.sim_id, b.sim_id)) or 'fight'
            dv_soc.stop_fight = stopped.append
            dv_rel.ask_yes_no = lambda o, t, text, ok, no, cb: asked.append((text, cb)) or True
            dv_rel.add_buff = lambda i, b: buffs2.append(b) or b is dv_rel.GUILT_BUFF
            dv_rel.notify_from = lambda i, t: notes.append((i.sim_id, t))
            dv_cfg.save_state = lambda s: None
            w['roll'] = 0.03
            st = {}
            for t in range(0, 60, 2):
                r._meet_rivals(st, info[1], info[2], t)
            assert len(rolls) == 1 and not fights                         # one chance per meeting
            w['dist'] = 30.0
            r._meet_rivals(st, info[1], info[2], 100)
            w['dist'], w['roll'] = 3.0, 0.029
            r._meet_rivals(st, info[1], info[2], 130)
            assert fights == [(1, 8)] and asked[0][0] == 'S1和S8为什么要这么做！制止他们？'
            asked[0][1](False)
            assert not st.get('calmed') and not notes
            asked[0][1](True)
            assert st['calmed'] and stopped == ['fight'] and buffs2 == [dv_rel.CALM_BUFF, dv_rel.GUILT_BUFF]
            assert notes == [(1, 'S1知道自己要学会接受这一切，ta不能要求S2也同样保持忠诚')]
            r._meet_rivals(st, info[1], info[2], 1000)
            assert len(fights) == 1                                       # never again
            ctx = types.SimpleNamespace(sim=sims[8], source=1, SOURCE_AUTONOMY=1, pick=None)
            fight_aff = make_aff('mixer_social_Fight_targeted_mean')
            assert dv_block._check(fight_aff, sims[1], ctx) is not None   # nor by the game's own autonomy
            ctx.source = 2
            assert dv_block._check(fight_aff, sims[1], ctx) is None       # the player still can
            assert r._rivals({'events_seen': ['baby:9', 'intimate:7:d3', 'partner:5']}, info[1], info[2]) == {7, 8, 9}
        finally:
            dv_block.calm_pairs = set()
            dv_cfg.save_state, dv.random = saved_state, saved_rnd
            for mod, vals in ((dv_soc, saved_s), (game, saved_g), (dv_rel, saved_r)):
                for k, v in vals.items():
                    setattr(mod, k, v)

        # A fight is queued without the game's own conditions
        made = []

        class FakeAOP:
            def __init__(self, aff, target, sa, si, **kw):
                assert (sa, kw) == ((aff, {}) if getattr(aff, 'is_super', False) else ('chat', {'push_super_on_prepare': True}))

            def test(self, ctx):
                return False

            def interaction_factory(self, ctx):
                made.append(types.SimpleNamespace(test=lambda **k: False))
                return types.SimpleNamespace(interaction=made[-1])

            @staticmethod
            def execute_interaction(inter):
                return True
        m_aop = types.ModuleType('interactions.aop')
        m_aop.AffordanceObjectPair = FakeAOP
        saved_aop = sys.modules.get('interactions.aop')
        sys.modules['interactions.aop'] = m_aop
        dv_soc._found.update({dv_soc.FIGHT: 'f', dv_soc.CHAT: 'chat'})
        try:
            got = dv_soc._start(dv_soc.FIGHT, None, None)
            assert got is made[0] and got.test(skip_safe_tests=False)
        finally:
            dv_soc._found.clear()
            sys.modules.pop('interactions.aop')
            if saved_aop is not None:
                sys.modules['interactions.aop'] = saved_aop

        # Before an engagement the object's marriage and engagement to others end; other lovers stay
        m_g = types.ModuleType('relationships.global_relationship_tuning')
        m_g.RelationshipGlobalTuning = types.SimpleNamespace(
            MARRIAGE_RELATIONSHIP_BIT='wed', ENGAGEMENT_RELATIONSHIP_BIT='eng', SIGNIFICANT_OTHER_RELATIONSHIP_BITS=('so',))
        had = {n: sys.modules.get(n) for n in ('relationships', 'relationships.global_relationship_tuning')}
        sys.modules['relationships'] = types.ModuleType('relationships')
        sys.modules['relationships.global_relationship_tuning'] = m_g
        bits = {(2, 7): {'wed'}, (2, 8): {'eng'}, (2, 9): {'so'}}

        class Tr:
            def __init__(self, me):
                self.me, self.spouse_sim_id = me, None

            def target_sim_gen(self):
                return [b for a, b in bits if a == self.me]

            def has_bit(self, other, bit):
                return bit in bits.get((self.me, other), ())
        people = {i: types.SimpleNamespace(sim_id=i, relationship_tracker=Tr(i)) for i in (1, 2, 7, 8, 9)}
        people[2].relationship_tracker.spouse_sim_id = 7
        keep = dv_rel.sim_info, dv_rel.end_romance

        def end(a, b, reset):
            assert reset is False
            was = a.relationship_tracker.spouse_sim_id == b.sim_id
            a.relationship_tracker.spouse_sim_id = None if was else a.relationship_tracker.spouse_sim_id
            return was
        try:
            dv_rel.sim_info, dv_rel.end_romance = people.get, end
            over = dv_rel.leave_others(people[1], people[2])
            assert people[2].relationship_tracker.spouse_sim_id is None and sorted((a.sim_id, b.sim_id, m) for a, b, m in over) == [(2, 7, True), (2, 8, False)]
        finally:
            dv_rel.sim_info, dv_rel.end_romance = keep
            for n, m in had.items():
                if m is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = m

        # A proposal from the object of devotion ends in an engagement whatever the game would have picked
        import importlib
        m_out = types.ModuleType('interactions.utils.outcome')

        class InteractionOutcomeTestBased:
            def __init__(self, fallback, tested):
                self._fallback_outcomes, self._prioritized_tested_outcomes = fallback, ()
                self._tested_outcomes = [types.SimpleNamespace(potential_outcomes=tested)]

            def decide(self, interaction, update_global_outcome_result=False):
                self._selected_outcome = 'game'
        m_out.InteractionOutcomeTestBased = InteractionOutcomeTestBased
        sys.modules['interactions.utils'] = types.ModuleType('interactions.utils')
        sys.modules['interactions.utils.outcome'] = m_out
        saved_name = game.sim_name
        try:
            importlib.reload(dv_soc)
            game.sim_name = lambda i: 'x'
            dv_cfg._cfg = {'pairs_parsed': [({'id': 1, 'name': 'A'}, {'id': 2, 'name': 'B'})]}
            no = types.SimpleNamespace(outcome=types.SimpleNamespace(loot_list=(make_aff('Rel_Loss'),), outcome_result='F'))
            yes = types.SimpleNamespace(outcome=types.SimpleNamespace(loot_list=(make_aff('Loot_Engaged'),), outcome_result='S'))

            def proposal(a, b, name='mixer_social_Propose_targeted_romance_relationship'):
                got = {}
                sim = lambda n: types.SimpleNamespace(sim_id=n, sim_info=n)
                inter = types.SimpleNamespace(affordance=make_aff(name), sim=sim(a), target=sim(b), global_outcome_result=None,
                                              store_result_for_outcome=lambda o, res: got.update(res=res))
                out = InteractionOutcomeTestBased([no], [no, yes])
                out.decide(inter, update_global_outcome_result=True)
                return out._selected_outcome, inter.global_outcome_result, getattr(out, '_selected_outcome_index', None)
            assert proposal(2, 1) == (yes.outcome, 'S', 3)
            assert proposal(1, 2)[0] == 'game'                            # not agreed by the player
            dv_soc._agreed.add((1, 2))
            assert proposal(1, 2)[0] is yes.outcome
            assert proposal(3, 1)[0] == 'game' and proposal(2, 1, 'mixer_social_Kiss')[0] == 'game'
        finally:
            game.sim_name = saved_name
            sys.modules.pop('interactions.utils.outcome')
            sys.modules.pop('interactions.utils')

    devoted_110()

    # 30b. Mini-panel: only the devotion meter, only while the active Sim is the devoted Sim
    r30m = dv.DevotedRunner()
    dv_cfg._cfg = {'pairs_parsed': [({'id': 1, 'name': 'A'}, {'id': 2, 'name': 'B'})]}
    r30m.state = {'pairs': {'1:2': {'setup_done': True, 'devotion': 45.4, 'devoted_name': 'A', 'object_name': 'B'}}}
    rows = r30m.mini_rows(1)
    assert len(rows) == 1 and rows[0]['percent'] == 45.4 and rows[0]['value'] == '45 / 100', rows
    assert r30m.mini_rows(2) == []          # playing the object of devotion: nothing shown
    assert r30m.mini_rows(9) == [] and r30m.mini_rows(None) == []
    written = []
    saved_mini, saved_active = dv_cfg.save_mini, game.active_sim
    try:
        dv_cfg.save_mini = lambda data: written.append(data)
        r30m.alarm = object()
        game.active_sim = lambda: types.SimpleNamespace(sim_id=2)
        r30m.write_mini()
        assert written[-1]['rows'] == []
        game.active_sim = lambda: types.SimpleNamespace(sim_id=1)
        r30m.write_mini()
        assert len(written) == 2 and written[-1]['rows'][0]['percent'] == 45.4
        r30m.write_mini()                   # unchanged and recent: not rewritten
        assert len(written) == 2
    finally:
        dv_cfg.save_mini, game.active_sim = saved_mini, saved_active

    # 30b2. Settings saved by the panel are picked up even if the file did not exist when the game loaded
    import tempfile as _tf
    _d30 = _tf.mkdtemp()
    _saved_cp = dv_cfg.config_path
    try:
        dv_cfg.config_path = lambda: os.path.join(_d30, 'SimKit_devoted_config.json')
        dv_cfg.load()
        assert dv_cfg.pairs() == [] and not dv_cfg.has_disk_changed()
        with open(dv_cfg.config_path(), 'w', encoding='utf-8') as _f:
            json.dump({'pairs': [{'devoted': {'id': 1, 'name': 'A'}, 'object': {'id': 2, 'name': 'B'}}]}, _f)
        assert dv_cfg.has_disk_changed()
        dv_cfg.load()
        assert [(d['id'], o['id']) for d, o in dv_cfg.pairs()] == [(1, 2)] and not dv_cfg.has_disk_changed()
    finally:
        dv_cfg.config_path = _saved_cp

    # 30c2. Romance with anyone but the object of devotion goes to zero (no more romantic interests), friendship stays
    class RomTracker:
        def __init__(self, vals):
            self.vals = vals

        def target_sim_gen(self):
            return iter(sorted({k[0] for k in self.vals}))

        def get_relationship_score(self, other, track):
            return self.vals.get((other, track))

        def set_relationship_score(self, other, value, track):
            self.vals[(other, track)] = value
    saved_tracks = dv_rel._tracks
    try:
        dv_rel._tracks = lambda: ('fri', 'rom')
        rt = RomTracker({(2, 'rom'): 40, (2, 'fri'): 30, (3, 'rom'): 25, (3, 'fri'): 50, (4, 'rom'): -10})
        cleared = dv_rel.clear_romance_with_others(types.SimpleNamespace(relationship_tracker=rt), 2)
        assert cleared == [3]
        assert rt.vals == {(2, 'rom'): 40, (2, 'fri'): 30, (3, 'rom'): 0, (3, 'fri'): 50, (4, 'rom'): -10}
    finally:
        dv_rel._tracks = saved_tracks

    # 30d. Attraction (Lovestruck): a devoted Sim's attraction to others is kept at most neutral
    m_rel = sys.modules.get('relationships') or types.ModuleType('relationships')
    m_at = types.ModuleType('relationships.attraction_tuning')

    class AttractionTuning:
        ATTRACTION_RELATIONSHIP_TRACK = 'attraction_track'
        BASE_ATTRACTION_VALUE = 0

    class AttractionService:
        def _update_attraction_value(self, actor_sim_id, target_sim_id):
            fake_rs.vals[(actor_sim_id, target_sim_id)] = fake_rs.turn_on.get((actor_sim_id, target_sim_id), 0)
    m_at.AttractionTuning = AttractionTuning
    m_at.AttractionService = AttractionService

    class FakeRel:
        def __init__(self, a, b):
            self.a, self.b = a, b

        def get_other_sim_id(self, sid):
            return self.b if sid == self.a else self.a

    class FakeRS:
        def __init__(self):
            self.vals, self.turn_on = {}, {}

        def has_relationship_track(self, a, b, track):
            return track == 'attraction_track' and (a, b) in self.vals

        def get_relationship_score(self, a, b, track):
            return self.vals.get((a, b))

        def set_relationship_score(self, a, b, value, track):
            self.vals[(a, b)] = value

        def get_all_sim_relationships(self, sid):
            return [FakeRel(a, b) for (a, b) in self.vals if a == sid]
    fake_rs = FakeRS()
    saved_rs = getattr(sys.modules['services'], 'relationship_service', None)
    sys.modules['services'].relationship_service = lambda: fake_rs
    sys.modules['relationships'] = m_rel
    sys.modules['relationships.attraction_tuning'] = m_at
    try:
        import importlib
        from simkit_devoted import attraction as dv_attr
        importlib.reload(dv_attr)          # load again now that the game's attraction classes exist
        dv_cfg._cfg = {'pairs_parsed': [({'id': 1, 'name': 'A'}, {'id': 2, 'name': 'B'})]}
        fake_rs.vals = {(1, 3): 60, (1, 2): 70, (1, 4): -20, (3, 1): 80}
        dv_attr.sweep(1, 2)
        assert fake_rs.vals == {(1, 3): 0, (1, 2): 70, (1, 4): -20, (3, 1): 80}, fake_rs.vals
        # the game works attraction out again (e.g. after learning a turn-on): still neutral towards others
        svc = AttractionService()
        fake_rs.turn_on = {(1, 3): 90, (1, 2): 95, (3, 1): 50}
        svc._update_attraction_value(1, 3)
        svc._update_attraction_value(1, 2)
        svc._update_attraction_value(3, 1)
        assert fake_rs.vals[(1, 3)] == 0 and fake_rs.vals[(1, 2)] == 95 and fake_rs.vals[(3, 1)] == 50
    finally:
        sys.modules.pop('relationships.attraction_tuning', None)
        if saved_rs is None:
            try:
                del sys.modules['services'].relationship_service
            except AttributeError:
                pass
        else:
            sys.modules['services'].relationship_service = saved_rs

    # 30c. Settings-page rows under each pair: the loyalty meter (a bar) and the shared relationship
    vr = dv.view_rows({'devotion': 45.44, 'fri': 12.2, 'rom': 30.6}, 'A', 'B')
    assert vr[0]['percent'] == 45.4 and vr[0]['value'] == '45 / 100' and 'A 对 B' in vr[0]['label']
    assert vr[1]['label'] == 'B → A' and vr[1]['value'] == '友谊 12 · 浪漫 31' and 'percent' not in vr[1]

    # 31. WW intimacy raises the relationship once per finished scene, by the configured amounts
    from simkit_ww_relationship import gain as wwg, config as ww_cfg
    assert ww_cfg.clamp_gain(80, 10) == 50.0 and ww_cfg.clamp_gain(-3, 10) == 0.0 and ww_cfg.clamp_gain('x', 10) == 10.0
    saved31 = {k: getattr(game, k) for k in ('instanced_sims', 'sim_interactions', 'sim_name', 'distance')}
    saved_add = wwg.add_gain
    try:
        gains = []
        wwg.add_gain = lambda info, other, rom, fri: gains.append((info, other, rom, fri))
        bed = types.SimpleNamespace(id=900)
        s1 = types.SimpleNamespace(sim_id=11, sim_info='i11')
        s2 = types.SimpleNamespace(sim_id=12, sim_info='i12')
        s3 = types.SimpleNamespace(sim_id=13, sim_info='i13')
        s4 = types.SimpleNamespace(sim_id=14, sim_info='i14')
        bed2 = types.SimpleNamespace(id=901)
        sex = make_aff('ww_sex_animation_Vaginal_Bed')
        scene = {'on': True}
        game.instanced_sims = lambda: [s1, s2, s3, s4]
        game.sim_interactions = lambda sim: ([(types.SimpleNamespace(affordance=sex,
                                                                    target=bed if sim.sim_id < 13 else bed2), True)]
                                             if scene['on'] else [])
        game.sim_name = lambda info: info
        game.distance = lambda a, b: 1.0                       # both couples are close, but use different beds
        ww_cfg._cfg = {'romance_gain': 10.0, 'friendship_gain': 5.0}
        r31 = wwg.WWRelationshipRunner()
        for _ in range(5):
            r31.tick()
        assert gains == []                                     # nothing until the scene ends
        scene['on'] = False
        r31.tick()
        assert gains == []
        r31.tick()
        assert sorted((g[0], g[1]) for g in gains) == [('i11', 12), ('i13', 14)], gains
        assert all(g[2] == 10.0 and g[3] == 5.0 for g in gains)
        r31.tick(); r31.tick()
        assert len(gains) == 2                                 # once per scene
    finally:
        wwg.add_gain = saved_add
        for k, v in saved31.items():
            setattr(game, k, v)

    # 32. 运行诊断: records queue adds (with the script mod that added them), cancels, game errors and snapshots,
    #     keeps only the last KEEP_SECONDS and writes them to SimKit_diagnostic.txt.
    sys.path.insert(0, os.path.join(PROJ, 'modules', 'diagnostics'))
    from simkit_diagnostics import recorder as dg
    saved32 = {k: getattr(game, k) for k in ('instanced_sims', 'sim_interactions')}
    saved_mods32 = {k: sys.modules.get(k) for k in ('interactions.interaction_queue', 'sims4', 'sims4.log')}
    o_enabled32 = dg._enabled
    try:
        dg._enabled = lambda: True
        m_iq = types.ModuleType('interactions.interaction_queue')

        class FakeQueue:
            def __init__(self, sim):
                self.sim = sim
                self.items = []

            def append(self, si):
                self.items.append(si)
                return True

        m_iq.InteractionQueue = FakeQueue
        m_s4 = types.ModuleType('sims4')
        m_s4log = types.ModuleType('sims4.log')
        m_s4log.callback_on_error_or_exception = None
        m_s4.log = m_s4log
        sys.modules['interactions.interaction_queue'] = m_iq
        sys.modules['sims4'] = m_s4
        sys.modules['sims4.log'] = m_s4log
        dg._state['installed'] = False
        dg._lines.clear()
        dg.install()
        assert getattr(FakeQueue.append, '_simkit_diag', False)

        sim32 = types.SimpleNamespace(sim_id=9001, level=0, position=types.SimpleNamespace(x=1.0, z=2.0),
                                      sim_info=types.SimpleNamespace(sim_id=9001, first_name='A', last_name='B'))
        q32 = FakeQueue(sim32)
        si32 = types.SimpleNamespace(affordance=make_aff('chickenCoop_ScatterFeed'), target=None,
                                     context=types.SimpleNamespace(source=types.SimpleNamespace(name='PIE_MENU')))
        # Added from inside a script mod: the .ts4script it was loaded from is named
        ns = {'__file__': 'C:\\Mods\\WW\\TURBODRIVER_WickedWhims_Scripts.ts4script\\wickedwhims\\x.pyc',
              'q': q32, 'si': si32}
        exec('def go():\n    return q.append(si)\nres = go()', ns)
        assert ns['res'] is True and q32.items == [si32]
        text = '\n'.join(t for _, t in dg._lines)
        assert 'queued A B: chickenCoop_ScatterFeed -> - [PIE_MENU] by TURBODRIVER_WickedWhims_Scripts.ts4script' in text, text
        # Mods that only wrap the game's Zone.update (outside it on the stack) are not named
        si32b = types.SimpleNamespace(affordance=make_aff('chickenCoop_ScatterFeed'), target=None,
                                      context=types.SimpleNamespace(source=types.SimpleNamespace(name='PIE_MENU')))
        ns_zone = {'__name__': 'zone', 'q': q32, 'si': si32b}
        exec('def update():\n    return q.append(si)', ns_zone)
        ns_wrap = {'__file__': 'C:\\Mods\\SimKit\\SimKit_Core.ts4script\\simkit_core\\hotkey.pyc', 'upd': ns_zone['update']}
        exec('def wrapper():\n    return upd()\nres = wrapper()', ns_wrap)
        assert dg._lines[-1][1].endswith('[PIE_MENU]'), dg._lines[-1][1]

        # Cancels: reason and caller recorded
        class FakeSI32:
            def __init__(self):
                self.sim = sim32
                self.affordance = make_aff('bed_Sleep')
                self.target = None
                self.context = types.SimpleNamespace(source=types.SimpleNamespace(name='SCRIPT'))

            def cancel(self, finishing_type, cancel_reason_msg, **kwargs):
                return 'cancelled'

        dg._patch(FakeSI32, 'cancel', dg._wrap_cancel)
        assert FakeSI32().cancel(1, 'SimSchedules: stuck fix') == 'cancelled'
        assert 'cancel A B: bed_Sleep -> - [SCRIPT] reason="SimSchedules: stuck fix"' in dg._lines[-1][1]

        # Game errors reach the file through the game's error callback
        m_s4log.callback_on_error_or_exception('boom in autonomy')
        assert 'GAME ERROR: boom in autonomy' in dg._lines[-1][1]

        # Snapshot: every Sim's place, running and queued interactions
        game.instanced_sims = lambda: [sim32]
        game.sim_interactions = lambda sim: [(si32, True), (FakeSI32(), False)]
        dg.snapshot()
        assert 'A B @ (1.0,2.0) L0 | doing: chickenCoop_ScatterFeed' in dg._lines[-1][1], dg._lines[-1][1]
        assert 'queued: bed_Sleep -> - [SCRIPT]' in dg._lines[-1][1]

        # Hygiene, how fast it falls, and the buffs when that is faster than usual
        saved_hyg = (game._stat_type, game.motive_percent)
        try:
            hyg = types.SimpleNamespace(max_value=100, min_value=-100, decay_rate=0.0694, times=1.0)
            hyg.get_decay_rate_modifier = lambda: hyg.times
            hyg.get_change_rate = lambda: -0.0694 * hyg.times
            game._stat_type = lambda name: name
            game.motive_percent = lambda info, name: 0.5
            sim32.sim_info.commodity_tracker = types.SimpleNamespace(get_statistic=lambda t: hyg)
            sim32.sim_info.Buffs = [types.SimpleNamespace(buff_type=make_aff('buff_Sweaty'))]
            dg.snapshot()
            assert dg._lines[-1][1].endswith('| hygiene: 50.0% (-2.1% per hour, decay x1)'), dg._lines[-1][1]
            hyg.times = 5.0
            dg.snapshot()
            assert dg._lines[-1][1].endswith('decay x5) buffs: buff_Sweaty'), dg._lines[-1][1]
        finally:
            game._stat_type, game.motive_percent = saved_hyg

        # While a Sim is asleep: what reaches them (broadcaster, who makes it and doing what), buffs they get,
        # and their energy when sleep ends on its own. Awake Sims are not recorded; a repeat is written once a minute.
        sleeping = [(types.SimpleNamespace(affordance=make_aff('bed_Sleep'), target=None,
                                           context=types.SimpleNamespace(source=types.SimpleNamespace(name='PIE_MENU'))), True)]
        game.sim_interactions = lambda sim: sleeping
        sim32.is_sim = True
        sim32.sim_info.get_sim_instance = lambda: sim32
        loud_si = types.SimpleNamespace(sim=types.SimpleNamespace(sim_info=types.SimpleNamespace(first_name='C', last_name='D')),
                                        affordance=make_aff('bunkBed_ClimbUp'), target=None,
                                        context=types.SimpleNamespace(source=types.SimpleNamespace(name='PIE_MENU')))

        class Broadcaster_Noise_Loud:
            broadcasting_object = 'object_bedSingle_BunkBed_Top'
            interaction = loud_si
            effects = [type('BroadcasterEffectAffordance', (), {})()]

            def apply_broadcaster_effect(self, affected_object):
                return 'applied'

        dg._patch(Broadcaster_Noise_Loud, 'apply_broadcaster_effect', dg._wrap_broadcast)
        dg._seen_broadcasts.clear()
        assert Broadcaster_Noise_Loud().apply_broadcaster_effect(sim32) == 'applied'
        assert ('reaches sleeping A B: Broadcaster_Noise_Loud from object_bedSingle_BunkBed_Top '
                '(C D: bunkBed_ClimbUp -> - [PIE_MENU]) effects: BroadcasterEffectAffordance') in dg._lines[-1][1], dg._lines[-1][1]
        n_b = len(dg._lines)
        Broadcaster_Noise_Loud().apply_broadcaster_effect(sim32)
        assert len(dg._lines) == n_b

        class BuffComponent:
            owner = sim32.sim_info

            def add_buff(self, buff_type, buff_reason=None, buff_source=None):
                return True

        dg._patch(BuffComponent, 'add_buff', dg._wrap_add_buff)
        BuffComponent().add_buff(make_aff('buff_Sleep_WokenUp'))
        assert 'buff on sleeping A B: buff_Sleep_WokenUp' in dg._lines[-1][1], dg._lines[-1][1]

        old_mp32 = game.motive_percent
        game.motive_percent = lambda info, name: 0.42 if name == 'motive_Energy' else None
        FakeSI32().cancel(1, 'Conditional Action: Exit Naturally')
        assert 'reason="Conditional Action: Exit Naturally" energy=42%' in dg._lines[-1][1], dg._lines[-1][1]
        game.motive_percent = old_mp32

        game.sim_interactions = lambda sim: []
        n_b = len(dg._lines)
        dg._seen_broadcasts.clear()
        Broadcaster_Noise_Loud().apply_broadcaster_effect(sim32)
        BuffComponent().add_buff(make_aff('buff_Happy'))
        assert len(dg._lines) == n_b

        # Old lines are dropped, the file holds the rest
        dg._lines.appendleft((0.0, 'very old line'))
        dg.write()
        body = open(dg.file_path(), encoding='utf-8').read()
        assert 'very old line' not in body and 'GAME ERROR: boom in autonomy' in body
        # Turned off: nothing more is recorded
        dg._enabled = lambda: False
        n32 = len(dg._lines)
        q32.append(si32)
        assert len(dg._lines) == n32
    finally:
        dg._enabled = o_enabled32
        for k, v in saved32.items():
            setattr(game, k, v)
        for k, v in saved_mods32.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    # Calling the chickens to the scattered feed is nobody's meal; eating real food still is
    from simkit_schedules import classify as cl32, config as cfg32
    c32 = cl32.Classifier(cfg32.KEYWORDS)
    for name in ('sI_AnimalObjects_Chickens_CallChickensToEat', 'si_Cowplant_Eat_And_Drain', 'generic_consume_food_smalldog'):
        assert not any(c32.matches(name, k) for k in c32.kw), name
    assert c32.matches('generic_consume_food', 'eat') and c32.matches('generic_food_Grab_Leftovers', 'eat')

    # 33. 防卡住: a Sim who has not moved, whose progress, needs and skills have not gone up for 15 game minutes is
    #     reset; needs going down does not count as change; moving, or any of those going up, starts the clock again.
    sys.path.insert(0, os.path.join(PROJ, 'modules', 'anti_stuck'))
    from simkit_anti_stuck import watcher as aw
    saved33 = {k: getattr(game, k) for k in ('instanced_sims', 'sim_interactions')}
    saved_oe33 = sys.modules.get('objects.object_enums')
    o_now33 = aw._now_minutes
    try:
        clock33 = [0.0]
        aw._now_minutes = lambda: clock33[0]
        real33 = [0.0]
        o_real33 = aw._real_seconds
        aw._real_seconds = lambda: real33[0]
        m_oe = types.ModuleType('objects.object_enums')
        m_oe.ResetReason = types.SimpleNamespace(RESET_EXPECTED='expected')
        sys.modules['objects.object_enums'] = m_oe

        class Stat33:
            def __init__(self, name, value):
                self.stat_type = type(name, (), {})
                self.value = value

            def get_value(self):
                return self.value

        hunger = Stat33('motive_Hunger', 50.0)
        fun = Stat33('motive_Fun', 20.0)
        cooking = Stat33('statistic_Skill_AdultMajor_HomestyleCooking', 3.0)
        info33 = types.SimpleNamespace(sim_id=3301, first_name='S', last_name='K', age=None,
                                       commodity_tracker=[hunger, fun], statistic_tracker=[],
                                       all_skills=lambda: [cooking])
        resets = []
        sim33 = types.SimpleNamespace(sim_id=3301, sim_info=info33, level=0,
                                      position=types.SimpleNamespace(x=5.0, z=5.0),
                                      reset=lambda reason, source, cause: resets.append(reason))
        dish_progress = Stat33('statistic_Crafting_Progress', 0.1)
        dish = types.SimpleNamespace(id=77, statistic_tracker=[dish_progress], commodity_tracker=None)
        cook_si = types.SimpleNamespace(affordance=make_aff('stove_Cook'), target=None,
                                        crafting_process=types.SimpleNamespace(current_ico=dish))
        game.instanced_sims = lambda: [sim33]
        game.sim_interactions = lambda sim: [(cook_si, True)]
        w = aw.Watcher()
        pace33 = [1.0]     # real seconds per game minute

        def step(minutes):
            clock33[0] += minutes
            real33[0] += minutes * pace33[0]
            w.tick()

        step(0)
        # Needs only going down for 14 minutes: not yet
        for _ in range(14):
            hunger.value -= 0.5
            step(1)
        assert resets == []
        # The dish getting closer to done starts the clock again
        dish_progress.value = 0.2
        step(1)
        for _ in range(14):
            step(1)
        assert resets == []
        # A need going up starts it again too; so does a skill; so does moving
        fun.value += 1
        step(1)
        for _ in range(14):
            step(1)
        cooking.value += 0.01
        step(1)
        for _ in range(14):
            step(1)
        sim33.position = types.SimpleNamespace(x=8.0, z=5.0)
        step(1)
        for _ in range(14):
            step(1)
        assert resets == [], resets
        # 15 minutes with none of it: reset once, then the clock starts again
        step(1)
        assert resets == ['expected'], resets
        for _ in range(14):
            step(1)
        assert resets == ['expected']
        # Cooking (the step moves on), eating (the food gets less) and new actions of what they do are not being stuck
        def quiet(n):
            for _ in range(n):
                step(1)

        def fresh():
            w.clear()
            del resets[:]
            step(0)

        proc33 = types.SimpleNamespace(phase_index=1, _current_turn=0, get_progress=lambda: 0)
        phase_si = types.SimpleNamespace(affordance=make_aff('counter_MakeFood_Staging_Basic'), target=None, process=proc33)
        food_left = Stat33('commodity_Object_Consumable', 100.0)
        plate = types.SimpleNamespace(id=88, statistic_tracker=None, commodity_tracker=[food_left])
        eat_si = types.SimpleNamespace(affordance=make_aff('generic_consume_food'), target=plate)
        stand_si = types.SimpleNamespace(affordance=make_aff('sim-stand'), target=None)

        def mixer33(mid, sup):
            return types.SimpleNamespace(id=mid, is_super=False, super_interaction=sup)

        for si, go_on in ((phase_si, lambda i: setattr(proc33, '_current_turn', i)),
                          (eat_si, lambda i: setattr(food_left, 'value', 100.0 - i)),
                          (eat_si, lambda i: setattr(sim33, 'queue', types.SimpleNamespace(running=mixer33(i, eat_si))))):
            game.sim_interactions = lambda sim, si=si: [(si, True)]
            sim33.queue = types.SimpleNamespace(running=None)
            fresh()
            for i in range(1, 5):
                quiet(13)
                go_on(i)
                step(1)
            assert resets == [], resets
            # and with nothing going on any more they are still found
            quiet(15)
            assert resets == ['expected'], resets
        # Idle animations of just standing do not hide a stuck Sim
        game.sim_interactions = lambda sim: [(stand_si, True)]
        fresh()
        for i in range(100, 115):
            sim33.queue = types.SimpleNamespace(running=mixer33(i, stand_si))
            step(1)
        assert resets == ['expected'], resets
        sim33.queue = types.SimpleNamespace(running=None)
        game.sim_interactions = lambda sim: [(cook_si, True)]
        # Everything they were doing and had queued is put back in order once the queue is open again
        saved_push33 = {k: getattr(game, k) for k in ('push', 'object_affordances', 'make_context')}
        try:
            pushed33, pings, refuse = [], [], set()

            class Ctx33:
                def __init__(self, source):
                    self.source = source

                def clone_for_sim(self, sim, **kw):
                    assert kw['insert_strategy'] == game.QueueInsertStrategy.LAST
                    return self

            PIE = game.InteractionContext.SOURCE_PIE_MENU

            def si33(name, target=None, source=PIE, user=True, **kw):
                return types.SimpleNamespace(affordance=make_aff(name), target=target, context=Ctx33(source),
                                             is_user_directed=user, **kw)

            def push_super33(aff, target, context, **params):
                assert not sim33.queue.locked
                if aff.__name__ in refuse:
                    return None
                pushed33.append((aff.__name__, target, context.source, params))
                return True

            sim33.push_super_affordance = push_super33
            game.make_context = lambda sim, *a: None
            game.push = lambda sim, aff, target: False
            sim33.run_full_autonomy_next_ping = lambda: pings.append(1)
            now33 = [[]]
            sim33.is_simulating = True
            sim33.queue = types.SimpleNamespace(running=None, locked=False)

            def reset33(reason, source, cause):
                resets.append(reason)
                now33[0] = []
                sim33.queue.locked = True

            def names33():
                return [p[0] for p in pushed33]

            sim33.reset = reset33
            game.sim_interactions = lambda sim: list(now33[0]) if sim is sim33 else []
            bed, toilet = types.SimpleNamespace(id=1), types.SimpleNamespace(id=2)
            bed_si, toilet_si = si33('bed_sleep', bed), si33('toilet-use-sitting', toilet, picked=1)
            toilet_si.aop = types.SimpleNamespace(interaction_parameters={'picked': 1})
            toilet_si.interaction_parameters = {'picked': 1, 'from_zone_id': 5}     # added when it was made
            idle_si = si33('stand_Passive', user=False, source='autonomy')
            own_si = si33('computer_Browse', source='autonomy', user=False)
            stuck33 = [(stand_si, True), (idle_si, False), (bed_si, False), (toilet_si, False), (own_si, False)]
            now33[0] = list(stuck33)
            fresh()
            quiet(15)
            assert resets == ['expected'] and pushed33 == []
            step(0)
            assert pushed33 == []           # the queue is still locked, though the Sim is simulating again
            sim33.queue.locked = False
            step(0)
            assert names33() == ['bed_sleep', 'toilet-use-sitting', 'computer_Browse'] and pings == [], pushed33
            assert pushed33[1][3] == {'picked': 1} and pushed33[2][2] == 'autonomy'
            # Stuck on the same order again: nothing is lost, it goes last
            now33[0] = list(stuck33)
            quiet(16)
            assert len(resets) == 2
            sim33.queue.locked = False
            del pushed33[:]
            step(0)
            assert names33() == ['toilet-use-sitting', 'computer_Browse', 'bed_sleep'], pushed33
            # Only an idea of their own is dropped when it gets them stuck twice; work or school is kept
            for src, kept in ((game.InteractionContext.SOURCE_AUTONOMY, []),
                              (game.InteractionContext.SOURCE_SCRIPT, ['si_Career'])):
                fresh()
                for _ in range(2):
                    now33[0] = [(si33('si_Career', source=src, user=False), False)]
                    del pushed33[:]
                    quiet(16)
                    sim33.queue.locked = False
                    step(0)
                assert names33() == kept, (src, pushed33)
            del pings[:]
            # Something that cannot be started does not take the rest with it
            refuse.add('bed_sleep')
            now33[0] = list(stuck33)
            fresh()
            del pushed33[:]
            quiet(15)
            sim33.queue.locked = False
            step(0)
            assert names33() == ['toilet-use-sitting', 'computer_Browse'] and pings == [], pushed33
            refuse.clear()
            # Had nothing to do: autonomy at once
            now33[0] = [(stand_si, True), (idle_si, False)]
            fresh()
            quiet(15)
            sim33.queue.locked = False
            step(0)
            assert pings == [1] and len(pushed33) == 2
            # A new order from the player starts the clock again
            now33[0] = [(stand_si, True)]
            fresh()
            quiet(14)
            now33[0] = [(stand_si, True), (bed_si, False)]
            quiet(14)
            assert resets == [], resets
            quiet(2)
            assert resets == ['expected'], resets
            sim33.queue.locked = False
            # Time running fast: 15 game minutes in a few seconds is not being stuck
            pace33[0] = 0.2
            now33[0] = [(stand_si, True), (bed_si, False)]
            fresh()
            quiet(40)
            assert resets == [], resets
            quiet(25)
            assert resets == ['expected'], resets
            sim33.queue.locked = False
            pace33[0] = 1.0
            # Someone the game resets along with them gets their things back too
            sim33b = types.SimpleNamespace(sim_id=3302, sim_info=types.SimpleNamespace(sim_id=3302, first_name='T',
                                           last_name='K', age=None), level=0, is_simulating=True,
                                           queue=types.SimpleNamespace(running=None, locked=False),
                                           position=types.SimpleNamespace(x=1.0, z=1.0))
            other33 = []
            sim33b.push_super_affordance = lambda aff, target, ctx, **k: other33.append(aff.__name__) or True
            theirs = [[(toilet_si, False)]]
            game.sim_interactions = lambda sim: list(now33[0]) if sim is sim33 else list(theirs[0])
            game.instanced_sims = lambda: [sim33, sim33b]

            def reset_both(reason, source, cause):
                reset33(reason, source, cause)
                theirs[0] = []
                sim33b.queue.locked = True

            sim33.reset = reset_both
            now33[0] = [(stand_si, True), (bed_si, False)]
            fresh()
            for i in range(15):
                sim33b.position = types.SimpleNamespace(x=float(i), z=1.0)
                step(1)
            sim33.queue.locked = sim33b.queue.locked = False
            step(0)
            assert resets == ['expected'] and other33 == ['toilet-use-sitting'], (resets, other33)
            game.instanced_sims = lambda: [sim33]
            sim33.reset = reset33
            # A dish is picked up where it was left, not started anew
            dish33 = types.SimpleNamespace(id=99, statistic_tracker=None, commodity_tracker=None)
            game.object_affordances = lambda obj, ctx: [make_aff('generic_food_Grab'), make_aff('crafting_resume')]
            craft = types.SimpleNamespace(phase_index=1, _current_turn=0, get_progress=lambda: 0, current_ico=dish33)
            now33[0] = [(stand_si, True), (si33('counter_MakeFood', process=craft), True),
                        (si33('stove_MakeFood', process=craft), False)]
            fresh()
            del pushed33[:]
            quiet(15)
            sim33.queue.locked = False
            step(0)
            assert [p[:2] for p in pushed33] == [('crafting_resume', dish33)], pushed33
            sim33.reset = lambda reason, source, cause: resets.append(reason)
            sim33.queue = types.SimpleNamespace(running=None)
            game.sim_interactions = lambda sim: [(cook_si, True)]
        finally:
            for k, v in saved_push33.items():
                setattr(game, k, v)
        # New animations: doing something is not being stuck; with nothing to do only autonomy is asked; something
        # queued that does not start is still found. One interaction both running and queued is one task.
        read_si = types.SimpleNamespace(affordance=make_aff('book_read'), target=None)
        nap_si = types.SimpleNamespace(affordance=make_aff('bed_Nap'), target=None)
        sim33.run_full_autonomy_next_ping = lambda: asked33.append(1)
        for doing, moving, want in (([(read_si, True), (read_si, False)], True, (0, 0)),
                                    ([(read_si, True), (read_si, False)], False, (1, 0)),
                                    ([(stand_si, True)], True, (0, 1)), ([(stand_si, True)], False, (1, 1)),
                                    ([(stand_si, True), (nap_si, False)], True, (1, 0))):
            asked33 = []
            game.sim_interactions = lambda sim, doing=doing: list(doing)
            setattr(sim33, aw.ANIMATED_ATTR, 0)
            fresh()
            for i in range(16):
                setattr(sim33, aw.ANIMATED_ATTR, i if moving else 0)
                step(1)
            assert (len(resets), len(asked33)) == want, (doing, moving, resets, asked33)
            assert len(aw.tasks(sim33)) == (0 if len(doing) == 1 else 1)
        # Shaving is one looping animation until its timer ends it: left alone while the timer runs, even with something
        # queued behind it; found once the timer is over or it was already cancelled
        cond33 = types.SimpleNamespace(_interval=60, _handle=object(), satisfied=False)

        class Group33(list):
            conditional_action = types.SimpleNamespace(interaction_action=types.SimpleNamespace(name='EXIT_NATURALLY'))
        shave_si = types.SimpleNamespace(affordance=make_aff('mirror_PubertyChanges_Shave_Face'), target=None,
                                         _conditional_action_manager=[Group33([cond33])], is_finishing=False)
        for handle, finishing, want in ((object(), False, 0), (None, False, 1), (object(), True, 1)):
            cond33._handle, shave_si.is_finishing = handle, finishing
            game.sim_interactions = lambda sim: [(stand_si, True), (shave_si, True), (shave_si, False), (nap_si, False)]
            fresh()
            quiet(16)
            assert len(resets) == want, (handle, finishing, resets)
        assert [t.name for t in aw.tasks(sim33)] == ['mirror_PubertyChanges_Shave_Face', 'bed_Nap']
        # A WickedWhims scene that is playing is left alone; one that is only queued is not
        ww_si = types.SimpleNamespace(affordance=make_aff('TURBODRIVER:WickedWhims_Sex_Animation_Default'), target=None)
        for running, want in ((True, 0), (False, 1)):
            game.sim_interactions = lambda sim, running=running: [(ww_si, running)]
            fresh()
            quiet(16)
            assert len(resets) == want, (running, resets)
        # Time stands still for everybody: the one who keeps the timeline busy is reset, not those waiting their turn
        o_behind33, o_busy33 = aw._behind, aw._keeping_busy
        try:
            late = [0.0]
            aw._behind = lambda: late[0]
            spin33 = types.SimpleNamespace(id=9, sim_id=9, is_sim=True, sim_info=types.SimpleNamespace(first_name='Q', last_name='K'),
                                           reset=lambda *a: hit33.append(9))
            other_busy = types.SimpleNamespace(id=8, sim_id=8, is_sim=True, sim_info=spin33.sim_info, reset=lambda *a: hit33.append(8))
            looks = [0]

            def busy33():
                looks[0] += 1
                return {8: other_busy, 9: spin33} if looks[0] % 3 == 0 else {9: spin33}
            aw._keeping_busy = busy33
            game.sim_interactions = lambda sim: [(stand_si, True)]

            def stand_still(seconds):
                for _ in range(seconds):
                    real33[0] += 1
                    late[0] += 0.7
                    w.tick()
            for paused, want in ((True, []), (False, [9])):
                hit33 = []
                fresh()
                late[0] = 2.0
                if paused:
                    aw._behind = lambda: None
                stand_still(12)
                aw._behind = lambda: late[0]
                assert hit33 == want, hit33
            # Making up for lost time: hours in seconds, nobody is judged until it is over
            del resets[:]
            late[0] = 120.0
            for _ in range(20):
                late[0] -= 5.0
                clock33[0] += 5
                real33[0] += 1
                w.tick()
            assert resets == [], resets
        finally:
            aw._behind, aw._keeping_busy = o_behind33, o_busy33
        # Who that is comes from the game's timeline: the owner at the root of whatever is due right now
        H = types.SimpleNamespace
        root33 = H(element=H(obj=H(id=5, reset=None), _parent_handle=None), when=None)
        tl33 = H(now=10, heap=[H(when=10, element=H(_parent_handle=root33)), H(when=11, element=H(_parent_handle=None, obj=H(id=6, reset=None))),
                               H(when=9, element=None)])
        had_sv33 = sys.modules.get('services')
        sys.modules['services'] = H(time_service=lambda: H(sim_timeline=tl33))
        try:
            assert list(aw._keeping_busy()) == [5]
        finally:
            sys.modules['services'] = had_sv33
        game.sim_interactions = lambda sim: [(cook_si, True)]
        # Babies are left alone
        saved_sit33 = {k: sys.modules.get(k) for k in ('sims', 'sims.sim_info_types')}
        m_sit = types.ModuleType('sims.sim_info_types')
        m_sit.Age = types.SimpleNamespace(BABY='baby', TODDLER='toddler')
        sys.modules.setdefault('sims', types.ModuleType('sims'))
        sys.modules['sims.sim_info_types'] = m_sit
        info33.age = 'baby'
        w.clear()
        del resets[:]
        for _ in range(40):
            step(1)
        assert resets == []
        for k, v in saved_sit33.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    finally:
        aw._now_minutes = o_now33
        aw._real_seconds = o_real33
        for k, v in saved33.items():
            setattr(game, k, v)
        if saved_oe33 is None:
            sys.modules.pop('objects.object_enums', None)
        else:
            sys.modules['objects.object_enums'] = saved_oe33

    # 33b. Looking for food: objects with nothing to eat are not gone through again every minute, food that appears is
    #      found at once, and all Sims share one look per tick
    from simkit_schedules import runner as rmod33
    saved33b = {k: getattr(game, k) for k in ('lot_objects', 'object_affordances', 'inventory_objects', 'carried_objects',
                                              'object_inventory', 'distance', 'is_spoiled', 'is_toddler')}
    try:
        looks = []
        chair_affs = [make_aff('chair_Thing_%d' % i) for i in range(40)]
        grab = make_aff('generic_food_Grab')
        lot = [types.SimpleNamespace(id=5000 + i, affs=chair_affs) for i in range(300)]
        fridge33 = types.SimpleNamespace(id=4999, affs=[make_aff('fridge_GrabLeftovers')],
                                         definition=types.SimpleNamespace(name='object_fridge1x1'))
        lot.append(fridge33)
        game.lot_objects = lambda: list(lot)

        def affs33(obj, ctx=None):
            looks.append(obj.id)
            return list(obj.affs)

        game.object_affordances = affs33
        game.inventory_objects = lambda sim: []
        game.carried_objects = lambda sim: []
        game.object_inventory = lambda obj: []
        game.distance = lambda a, b: 1.0
        game.is_spoiled = lambda obj: False
        game.is_toddler = lambda info: False
        run33 = rmod33.Runner() if hasattr(rmod33, 'Runner') else type(rmod33.RUNNER)()
        sims33 = [types.SimpleNamespace(sim_id=i, sim_info=None) for i in range(4)]

        def minute33():
            del looks[:]
            run33._tick_cache = {}
            run33._tick_no += 1
            return [[(c[0], c[4].id) for c in run33._eat_candidates(s, False)] for s in sims33]

        assert minute33() == [[(2, 4999)]] * 4
        first = len(looks)
        assert minute33() == [[(2, 4999)]] * 4
        assert len(looks) <= 3 and first > 300, (first, len(looks))
        lot.append(types.SimpleNamespace(id=9000, affs=[grab], crafting_component=object()))
        assert minute33() == [[(1, 9000), (2, 4999)]] * 4 and len(looks) <= 6
        # An object that can offer food only later on is noticed too
        lot[0].affs = chair_affs + [grab]
        found = 0
        for _ in range(2 * rmod33.NO_FOOD_RECHECK_TICKS):
            found = found or (1, 5000) in minute33()[0]
        assert found
    finally:
        for k, v in saved33b.items():
            setattr(game, k, v)

    # 33c. The catalog keeps the latest 正式版 and the latest 测试版 of a module, whichever of them is built
    sys.path.insert(0, PROJ)
    import build_and_deploy as bd33
    rel1 = {'id': 'm', 'version': '1.0.9', 'channel': '正式版'}
    test2 = {'id': 'm', 'version': '1.0.10', 'channel': '测试版'}
    rel3 = {'id': 'm', 'version': '1.0.11', 'channel': '正式版'}
    assert bd33.merge_channels(rel1, {'id': 'm', 'version': '1.0.8'}) == rel1
    assert bd33.merge_channels(test2, None) == test2
    both = bd33.merge_channels(test2, rel1)
    assert both == dict(rel1, test_version=test2)
    assert bd33.merge_channels(test2, both) == both and bd33.merge_channels(rel1, both) == both
    assert bd33.merge_channels(rel1, test2) == both
    assert bd33.merge_channels(rel3, both) == rel3 and bd33.merge_channels(rel3, test2) == rel3

    # 34. Cooking, recreation and animal care follow the same mandatory / recommended rules as the older activities
    from simkit_schedules import activities, i18n
    import weakref
    saved34 = {k: getattr(game, k) for k in ('instanced_sims', 'sim_interactions', 'lot_objects', 'object_affordances',
                                             'inventory_objects', 'push', 'cancel', 'motive_percent', 'distance',
                                             'age_name', 'in_active_household', 'active_household_infos', '_stat_type',
                                             'active_sim')}
    saved_fun34 = activities.push_fun
    saved_ci = {k: sys.modules.get(k) for k in ('crafting', 'crafting.crafting_interactions')}
    saved_occ34 = getattr(sys.modules['services'], 'animal_service', None)
    try:
        for t in activities.TASKS:
            # Rules in the schedule itself
            kind = schedule.TASK_KIND[t]
            for mode in ('require', 'suggest'):
                ss, errs = schedule.parse_schedules([{'id': 1, 'name': 'S', 'members': [], 'autonomy': {},
                                                      'blocks': [{'task': t, 'start': '10:00', 'end': '12:00', 'mode': mode}]}])
                assert not errs and ss[0].block_mode(ss[0].blocks[0]) == mode
                # 'require': never on their own outside the block; 'suggest': free to
                assert ss[0].autonomy_on(kind, dow=1, minute=900) == (mode == 'suggest')
                assert ss[0].block_carry_over(ss[0].blocks[0]) == (mode == 'suggest')
            for lang in i18n.TABLES:
                assert 'act_' + t in i18n.TABLES[lang], (lang, t)
        # The cooking switch (with quick meals) is not touched by a mandatory cooking block
        ss, _ = schedule.parse_schedules([{'id': 1, 'members': [], 'autonomy': {'cooking': True},
                                           'blocks': [{'task': 'cooking', 'start': '10:00', 'end': '12:00', 'mode': 'require'}]}])
        assert ss[0].autonomy_on('cooking')

        class FunStat:
            pass

        motives = {'motive_Fun': 0.3}
        game._stat_type = lambda name: FunStat if name == 'motive_Fun' else None
        game.motive_percent = lambda info, name: motives.get(name)
        game.distance = lambda a, b: 1.0
        game.in_active_household = lambda info: True
        game.age_name = lambda info: getattr(info, 'age_n', 'adult')
        autonomy_block.clear_cache()

        def sim34(sid, age='adult'):
            info = types.SimpleNamespace(sim_id=sid, first_name='A', last_name=str(sid), age_n=age, age=None,
                                         species=types.SimpleNamespace(name='HUMAN'))
            return types.SimpleNamespace(sim_id=sid, id=sid, sim_info=info, position=None, level=0)

        queues = {}
        cancelled = []
        game.sim_interactions = lambda sim: list(queues.get(sim.sim_id, []))
        game.cancel = lambda si, reason, as_user=False: cancelled.append(si)

        def si34(aff, target=None, source=2, **kw):
            d = dict(affordance=aff, target=target, context=types.SimpleNamespace(source=source), visible=True,
                     has_been_canceled=False, user_canceled=False, is_user_directed=source == 2)
            d.update(kw)
            class S:
                pass
            s = S()
            s.__dict__.update(d)
            return s

        pushed = []

        def push34(sim, aff, obj):
            if aff in refuse:
                return False
            pushed.append((sim.sim_id, aff.__name__, getattr(obj, 'id', None)))
            queues.setdefault(sim.sim_id, []).append((si34(aff, obj), False))
            return True
        refuse = set()
        game.push = push34

        def state34(task, mode, sid=1, carry=False):
            key = (1, ('carry', 0) if carry else 0, 5, task, mode)
            st = runner.TaskState(key, task, 0, 'S', mode)
            st.begin_tick = r._tick_no
            r.states[sid] = st
            return st

        def run34(sim, st, start=True):
            """What is queued starts running (or, start=False, everything is finished)."""
            r._tick_no += 1
            q = queues.get(sim.sim_id, [])
            queues[sim.sim_id] = [(si, True) for si, _x in q] if start else []
            r._handle(sim, st, {'give_up_after_failed_attempts': 6})

        r.states = {}
        r._pushed_sis = weakref.WeakSet()
        r._tick_no = 100
        S1, S2 = sim34(1), sim34(2)
        game.instanced_sims = lambda: [S1, S2]

        # --- animals
        class Aff34(type):
            pass

        def chore_aff(name, allowed):
            def pot(target, context, **kw):
                return [types.SimpleNamespace(test=lambda ctx: allowed(target))]
            return type(name, (object,), {'potential_interactions': staticmethod(pot)})

        def obj34(oid, affs, **kw):
            states = kw.pop('states', None)
            o = types.SimpleNamespace(id=oid, affs=affs, **kw)
            if states is not None:
                o.state_component = types.SimpleNamespace(values=lambda: [type(n, (), {}) for n in o.states])
                o.states = states
            return o
        a_clean = chore_aff('sI_AnimalObjects_LivestockPen_Inside_CleanShed', lambda o: True)
        a_feed = chore_aff('sI_AnimalObjects_LivestockPen_Inside_RefillFeed', lambda o: not o.full)
        a_coopclean = chore_aff('empty_Trash_AnimalObject_Home_Coop', lambda o: True)
        a_scatter = chore_aff('sI_AnimalObjects_Chickens_Coop_FeedChickens', lambda o: True)
        a_bowl = chore_aff('petBowl_FillBowl_CallPets', lambda o: not o.full)
        a_bug = chore_aff('si_InsectFarm_Feed', lambda o: not o.full)
        a_cheat = chore_aff('insectFarm_Feed_Cheat', lambda o: True)
        pen = obj34(10, [a_clean, a_feed], states=['Dirty_Neutral'], full=False)
        coop = obj34(11, [a_coopclean, a_scatter], states=['Dirty_Dirty', 'upgrade_X_NotStarted_Autofeed'])
        bowl = obj34(12, [a_bowl], full=False)
        farm = obj34(13, [a_cheat, a_bug], full=False)
        lot = [pen, coop, bowl, farm]
        game.lot_objects = lambda: list(lot)
        game.inventory_objects = lambda sim: []
        game.object_affordances = lambda obj, ctx: list(getattr(obj, 'affs', ()))
        sys.modules['services'].animal_service = lambda: types.SimpleNamespace(get_current_occupancy=lambda oid: 1)
        cat = types.SimpleNamespace(species=types.SimpleNamespace(name='CAT'))
        game.active_household_infos = lambda: [S1.sim_info, cat]

        def chores(sim):
            return sorted(k for k, _o, _a in activities.chores_to_do(sim, lambda oid: False))
        # A shed that is only slightly used is not cleaned; the dirty coop is
        assert chores(S1) == [(10, 'shed_feed'), (11, 'coop_clean'), (11, 'coop_feed'), (12, 'bowl'), (13, 'insects')], chores(S1)
        pen.states = ['Dirty_VeryDirty']
        assert (10, 'shed_clean') in chores(S1)
        pen.states = ['Dirty_Clean']
        game.active_household_infos = lambda: [S1.sim_info]
        assert (12, 'bowl') not in chores(S1)       # no cat or dog in the household
        game.active_household_infos = lambda: [S1.sim_info, cat]
        coop.states = ['Dirty_Clean', 'upgrade_X_Completed_Autofeed']
        assert not [c for c in chores(S1) if c[0] == 11]
        sys.modules['services'].animal_service = lambda: types.SimpleNamespace(get_current_occupancy=lambda oid: 0)
        assert (10, 'shed_feed') not in chores(S1)  # empty barn
        sys.modules['services'].animal_service = lambda: types.SimpleNamespace(get_current_occupancy=lambda oid: 1)
        coop.states = ['Dirty_Clean']
        lot[:] = [coop, farm]

        # Two Sims with the same block split the chores; nobody follows the other to the coop; chickens fed once
        st1, st2 = state34('animals', 'require', 1), state34('animals', 'require', 2)
        run34(S1, st1); run34(S2, st2)
        assert [(p[0], p[2]) for p in pushed] == [(1, 11), (2, 13)], pushed
        farm.full = True
        run34(S1, st1); run34(S2, st2)
        assert st1.status == st2.status == 'running'
        run34(S2, st2, start=False)
        assert st2.status == 'done', (st2.status, st2.note)
        run34(S1, st1, start=False)
        assert st1.status == 'done' and len(pushed) == 2, (st1.status, pushed)
        # Fed again in the next block
        r._tick_no += 100
        assert activities.chores_to_do(S1, lambda oid: r._fed_tick.get(oid, -1) >= r._tick_no)

        # Mandatory stops what the Sim is doing; recommended waits for it
        busy = si34(make_aff('computer_BrowseWeb'), source=1)
        for mode in ('require', 'suggest'):
            del pushed[:], cancelled[:]
            queues[1] = [(busy, True)]
            st1 = state34('animals', mode, 1)
            r._handle(S1, st1, {})
            if mode == 'require':
                assert cancelled == [busy] and pushed and st1.status == 'queued', (cancelled, pushed, st1.status)
            else:
                assert not cancelled and not pushed and st1.status == 'waiting'
        # Nothing to do: skipped. Refused forever: given up, not tried endlessly
        lot[:] = [farm]
        queues[1] = []
        st1 = state34('animals', 'require', 1)
        run34(S1, st1)
        assert st1.status == 'skipped' and not pushed[1:]
        farm.full = False
        refuse.add(a_bug)
        st1 = state34('animals', 'require', 1)
        for _ in range(8):
            run34(S1, st1)
        assert st1.status in ('gave_up', 'skipped'), st1.status
        refuse.clear()
        # Too young
        st1 = state34('animals', 'require', 1)
        S1.sim_info.age_n = 'toddler'
        run34(S1, st1)
        assert st1.status == 'skipped' and st1.note == 'too young'
        S1.sim_info.age_n = 'adult'

        # --- cooking
        ci = types.ModuleType('crafting.crafting_interactions')
        ci.StartCraftingAutonomouslySuperInteraction = type('StartCraftingAutonomouslySuperInteraction', (), {})
        sys.modules['crafting'] = types.ModuleType('crafting')
        sys.modules['crafting.crafting_interactions'] = ci
        base = ci.StartCraftingAutonomouslySuperInteraction
        autonomy_block.clear_cache()
        cook1 = type('fridge_CookAutonomously', (base,), {})
        cookg = type('fridge_CookGroupMeal_Autonomously', (base,), {})
        snack = type('fridge_GrabSnackAutonomously', (base,), {})
        party = type('fridge_Cook_SpookyPartyFood_Autonomously', (base,), {})
        lot[:] = [obj34(20, [snack, party, cook1, cookg])]
        assert [a.__name__ for _r, _o, a in activities.cook_candidates(S1)] == ['fridge_CookGroupMeal_Autonomously', 'fridge_CookAutonomously']
        game.instanced_sims = lambda: [S1]
        assert activities.cook_candidates(S1)[0][2] is cook1
        assert 'cooking' in autonomy_block.categories(cook1) and 'cooking' not in autonomy_block.categories(snack)
        del pushed[:]
        queues[1] = []
        st1 = state34('cooking', 'suggest', 1)
        run34(S1, st1)
        assert pushed == [(1, 'fridge_CookAutonomously', 20)] and st1.status == 'queued'
        run34(S1, st1)
        assert st1.status == 'running'
        # The gap between two steps of the dish is not the end of it, and no second meal is started
        run34(S1, st1, start=False)
        assert st1.status == 'pending'
        recipe = types.SimpleNamespace(__name__='recipe_Food_Homestyle_Pasta', recipe_tags=())
        queues[1] = [(si34(make_aff('counter_Assemble'), source=3, crafting_process=types.SimpleNamespace(recipe=recipe)), False)]
        run34(S1, st1)
        assert st1.status == 'running'
        for _ in range(activities.NEXT_STEP_WAIT + 2):
            run34(S1, st1, start=False)
        assert st1.status == 'done' and len(pushed) == 1, (st1.status, pushed)
        # Mandatory: an interrupted dish is taken up again (the Sim's own unfinished dish first)
        st1 = state34('cooking', 'require', 1)
        run34(S1, st1); run34(S1, st1)
        st1.si.has_been_canceled = True
        resume = make_aff('crafting_resume_SuperInteraction')
        dish = obj34(21, [resume], crafting_component=object(),
                     get_crafting_process=lambda: types.SimpleNamespace(is_complete=False, crafter_sim_id=1, recipe=recipe))
        lot.append(dish)
        run34(S1, st1, start=False)
        assert st1.status == 'pending'
        run34(S1, st1, start=False)
        assert pushed[-1] == (1, 'crafting_resume_SuperInteraction', 21), pushed
        lot[:] = []
        queues[1] = []
        st1 = state34('cooking', 'suggest', 1)
        run34(S1, st1)
        assert st1.status == 'skipped'

        # --- exercise
        class Exercise34:
            pass
        activities._commodities['StaticCommodity_Excercise'] = Exercise34
        autonomy_block.clear_cache()

        def gym(name, *flags, **kw):
            a = make_aff(name)
            a.commodity_flags = frozenset(flags)
            for k, v in kw.items():
                setattr(a, k, v)
            return a
        tread = gym('treadmill_Workout', Exercise34)
        weights = gym('WorkoutMachine_Workout_HighSkill', Exercise34)
        climb = gym('treadmill_Rock_ClimbingWall_Climb_2')
        swim = gym('pool-swim', FunStat)
        for a in (tread, weights, climb, gym('si_Yoga_Routine_ChildFriendly'), gym('punchingBag_Box', Exercise34)):
            assert autonomy_block.categories(a) == {'exercise'}, (a.__name__, autonomy_block.categories(a))
        assert autonomy_block.categories(swim) == {'exercise', 'recreation'}
        for n in ('pool-swim_Dog', 'pool-swim_Mermaid_Sunbathe', 'treadmill_Rock_ClimbingWall_Watch', 'mentor_Treadmill'):
            assert 'exercise' not in autonomy_block.categories(gym(n)), n
        gear = [tread]
        saved_ex34 = activities.push_exercise

        def fake_gym(sim, skipped):
            if not gear:
                return None
            s = si34(gear[0], source=1)
            queues.setdefault(sim.sim_id, []).append((s, False))
            return s
        activities.push_exercise = fake_gym
        try:
            for mode in ('require', 'suggest'):
                # Mandatory stops what they are doing, recommended waits for it
                del cancelled[:]
                queues[1] = [(busy, True)]
                st1 = state34('exercise', mode, 1)
                r._handle(S1, st1, {})
                assert (cancelled == [busy] and st1.status == 'queued') if mode == 'require' else (
                    not cancelled and st1.status == 'waiting'), (mode, st1.status)
                queues[1] = []
                st1 = state34('exercise', mode, 1)
                run34(S1, st1); run34(S1, st1)
                assert st1.status == 'running', st1.status
                # Setting up the climbing wall ends, climbing follows: still the same workout
                run34(S1, st1, start=False)
                queues[1] = [(si34(climb, source=3), False)]
                run34(S1, st1)
                assert st1.status == 'running'
                # The game ends the workout: done, not started again
                for _ in range(activities.NEXT_STEP_WAIT + 3):
                    run34(S1, st1, start=False)
                assert st1.status == 'done' and not queues[1], st1.status
                # Interrupted: mandatory goes back to it
                st1 = state34('exercise', mode, 1)
                run34(S1, st1); run34(S1, st1)
                st1.si.has_been_canceled = True
                for _ in range(activities.NEXT_STEP_WAIT + 3):
                    if queues[1] and not queues[1][0][1]:
                        break
                    run34(S1, st1, start=False)
                assert st1.status == ('queued' if mode == 'require' else 'done'), (mode, st1.status)
            # Hurt or almost starving: the game stops the workout, and they are not sent back to it
            queues[1] = []
            st1 = state34('exercise', 'require', 1)
            run34(S1, st1); run34(S1, st1)
            st1.si.has_been_canceled = True
            st1.si.finishing_type = 'FinishingType.CONDITIONAL_EXIT'
            for _ in range(activities.NEXT_STEP_WAIT + 3):
                run34(S1, st1, start=False)
            assert st1.status == 'done', st1.status
            gear[:] = []
            queues[1] = []
            st1 = state34('exercise', 'require', 1)
            for _ in range(activities.FUN_RETRY * 7):
                run34(S1, st1)
            assert st1.status == 'gave_up', st1.status
        finally:
            activities.push_exercise = saved_ex34
        # Not on their own outside a mandatory block; swimming is fine in a block for either
        r.states = {}
        r.schedules, _ = schedule.parse_schedules([{'id': 1, 'name': 'S', 'members': [{'id': 1, 'name': 'A 1'}], 'autonomy': {},
                                                    'blocks': [{'task': t, 'start': '10:00', 'end': '12:00', 'mode': 'require'}
                                                               for t in ('exercise', 'recreation')]}])
        r.any_autonomy_limits = True
        queues[1] = []
        assert autonomy_block.block_reason(tread, S1) and autonomy_block.block_reason(swim, S1)
        for t in ('exercise', 'recreation'):
            state34(t, 'require', 1)
            assert not autonomy_block.block_reason(swim, S1), t
            assert bool(autonomy_block.block_reason(tread, S1)) == (t == 'recreation')
        r.states = {}

        # --- recreation
        tv = make_aff('tv_Watch_Comedy')
        tv.commodity_flags = frozenset((FunStat,))
        chat = make_aff('social_Chat')
        chat.commodity_flags = frozenset((FunStat,))
        chat.is_social = True
        autonomy_block.clear_cache()
        assert autonomy_block.categories(tv) == {'recreation'} and not autonomy_block.categories(chat)
        found = [tv]

        def fake_fun(sim, skipped):
            if not found:
                return None
            s = si34(found[0], source=1)
            queues.setdefault(sim.sim_id, []).append((s, False))
            return s
        activities.push_fun = fake_fun
        for mode in ('require', 'suggest'):
            del cancelled[:]
            queues[1] = []
            motives['motive_Fun'] = 0.3
            st1 = state34('recreation', mode, 1)
            run34(S1, st1)
            assert st1.status == 'queued'
            run34(S1, st1)
            assert st1.status == 'running' and not cancelled
            motives['motive_Fun'] = 0.6
            run34(S1, st1, start=False)      # ended before Fun is full: another one
            assert st1.status == 'queued', st1.status
            run34(S1, st1)
            motives['motive_Fun'] = 1.0
            run34(S1, st1)
            assert st1.status == 'done' and len(cancelled) == 1, (st1.status, cancelled)
            # Not bored: recommended skips from 80%, mandatory only when full
            queues[1] = []
            motives['motive_Fun'] = 0.85
            st1 = state34('recreation', mode, 1)
            run34(S1, st1)
            assert st1.status == ('skipped' if mode == 'suggest' else 'queued')
        # The block ends: what the schedule started stops, what the player chose stays
        for mine in (True, False):
            del cancelled[:]
            s = si34(tv, source=1 if mine else 2)
            if mine:
                r._mark_pushed(s)
            queues[1] = [(s, True)]
            r._end_block(S1, state34('recreation', 'require', 1))
            assert cancelled == ([s] if mine else [])
        # Outside a mandatory block Sims do not do it on their own; inside it they may
        r.states = {}
        r.schedules, _ = schedule.parse_schedules([{'id': 1, 'name': 'S', 'members': [{'id': 1, 'name': 'A 1'}], 'autonomy': {},
                                                    'blocks': [{'task': 'recreation', 'start': '10:00', 'end': '12:00', 'mode': 'require'}]}])
        r.any_autonomy_limits = True
        queues[1] = []
        assert autonomy_block.block_reason(tv, S1)
        state34('recreation', 'require', 1)
        assert not autonomy_block.block_reason(tv, S1)
        # Nothing fun: does not search again every minute
        found[:] = []
        motives['motive_Fun'] = 0.2
        st1 = state34('recreation', 'suggest', 1)
        run34(S1, st1)
        assert st1.status == 'waiting' and st1.step_wait_until > r._tick_no + 5
        for _ in range(activities.FUN_RETRY * 7):
            run34(S1, st1)
        assert st1.status == 'gave_up', st1.status
        # Autonomous cooking switched off: a cooking block still cooks, quick meals stay off
        r.states = {}
        r.schedules, _ = schedule.parse_schedules([{'id': 1, 'name': 'S', 'members': [{'id': 1, 'name': 'A 1'}],
                                                    'autonomy': {'cooking': False},
                                                    'blocks': [{'task': 'cooking', 'start': '10:00', 'end': '12:00', 'mode': 'suggest'}]}])
        assert autonomy_block.block_reason(cook1, S1) and autonomy_block.block_reason(snack, S1)
        state34('cooking', 'suggest', 1)
        assert not autonomy_block.block_reason(cook1, S1)
        assert autonomy_block.block_reason(snack, S1)
    finally:
        for k, v in saved_ci.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        activities.push_fun = saved_fun34
        activities._commodities.clear()
        for k, v in saved34.items():
            setattr(game, k, v)
        if saved_occ34 is None:
            try:
                del sys.modules['services'].animal_service
            except AttributeError:
                pass
        r.states = {}
        autonomy_block.clear_cache()

    # 35. The activity list the panel shows comes with the schedules module and matches what the module can do
    with open(os.path.join(PROJ, 'modules', 'schedules', 'module.json'), encoding='utf-8') as f:
        meta35 = json.load(f)
    acts35 = meta35['activities']
    assert [a['key'] for a in acts35] == list(schedule.TASKS)
    for a in acts35:
        assert a['kind'] == schedule.TASK_KIND[a['key']]
        assert a['label'] and a['accent'].startswith('#') and a['bg'].startswith('#')
        assert set(a['hints']) == {'suggest', 'require', 'suggest_carry', 'suggest_window', 'require_carry', 'require_window'}
        assert (os.path.isfile(os.path.join(PROJ, 'modules', 'schedules', a['icon']))
                or os.path.isfile(os.path.join(PROJ, 'assets', 'icons', a['icon']))), a['icon']

    # 36. CC 管理: finds CAS files, puts chosen ones in the bin through the panel's after-game list, 30 days, restore
    import shutil
    import struct
    import tempfile
    import zlib
    sys.path.insert(0, os.path.join(PROJ, 'modules', 'cc_manager'))
    from simkit_cc_manager import library as cclib, package as ccpkg, recycle as ccbin, worn as ccworn

    def casp36(version, body_type, item, age_gender=0x2030):
        name = 'yfHair_测试'.encode('utf-16-be')
        d = struct.pack('<III', version, 0, 0) + bytes([len(name)]) + name + struct.pack('<fHIIB', 1.0, 0, item, 0, 0)
        d += b'\0' if version >= 39 else b''
        d += b'\0\0' if version >= 50 else b''
        d += struct.pack('<I2Q', 2, 1, 2) if version >= 51 else b'\0' * (16 if version >= 41 else 8)
        d += b'\0' * (8 if version > 36 else 4)
        d += struct.pack('<I', 3) + b'\7' * (3 * (6 if version >= 37 else 4))
        d += b'\0' * (12 + (4 if version >= 43 else 0) + 1)
        return d + struct.pack('<III', body_type, 0, age_gender) + b'\0' * 40

    def package36(path, entries, shared_group=False):
        """entries: [(type, instance, data)]"""
        body, index = b'', struct.pack('<I', 2 if shared_group else 0) + (struct.pack('<I', 0) if shared_group else b'')
        for kind, inst, data in entries:
            packed = zlib.compress(data)
            index += struct.pack('<I', kind) + (b'' if shared_group else struct.pack('<I', 0))
            index += struct.pack('<IIIIIHH', inst >> 32, inst & 0xFFFFFFFF, 96 + len(body),
                                 len(packed) | 0x80000000, len(data), 0x5A42, 1)
            body += packed
        head = bytearray(96)
        head[:4] = b'DBPF'
        struct.pack_into('<I', head, 4, 2)
        struct.pack_into('<I', head, 36, len(entries))
        struct.pack_into('<I', head, 44, len(index))
        struct.pack_into('<Q', head, 64, 96 + len(body))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(bytes(head) + body + index)

    for v36 in (27, 36, 37, 41, 43, 49, 50, 51):
        assert ccpkg.parse_casp(casp36(v36, 38, 77)) == (38, 77, 0x2030), v36

    tmp36 = tempfile.mkdtemp()
    base36, saved_watcher = paths._base, ccbin.start_watcher
    try:
        user36 = os.path.join(tmp36, 'mods', 'The Sims 4')
        mods36 = os.path.join(user36, 'Mods')
        sk36 = os.path.join(mods36, 'SimKit')
        os.makedirs(sk36)
        open(os.path.join(user36, 'Options.ini'), 'w').close()
        paths._base = sk36
        assert cclib.mods_root() == mods36
        P1, P2, P3 = 0xF000000000000001, 0xF000000000000002, 0xF000000000000003
        hair = os.path.join('CC', '头发.package')
        package36(os.path.join(mods36, hair), [(ccpkg.CASP, P1, casp36(49, 2, 5)), (ccpkg.CASP, P2, casp36(49, 2, 5))], True)
        package36(os.path.join(mods36, 'merged.package'), [(ccpkg.CASP, P3, casp36(51, 6, 1)), (ccpkg.CASP, 9, casp36(51, 38, 2)),
                                                          (ccpkg.SKINTONE, 10, b'x')])
        package36(os.path.join(mods36, 'nose.package'), [(ccpkg.SCULPT, 11, b'x')])
        package36(os.path.join(mods36, 'sofa.package'), [(0xC0DB5AE7, 12, b'x'), (0x015A1849, 13, b'x')])
        package36(os.path.join(mods36, 'BigMod', 'BigMod_Tuning.package'), [(ccpkg.CASP, 14, casp36(49, 6, 1))])
        open(os.path.join(mods36, 'BigMod', 'BigMod.ts4script'), 'w').close()
        package36(os.path.join(sk36, 'own.package'), [(ccpkg.CASP, 15, casp36(49, 6, 1))])
        for bad, data in (('empty', b''), ('cut', b'DBPF' + struct.pack('<I', 2) + b'\1' * 100)):
            with open(os.path.join(mods36, bad + '.package'), 'wb') as f:
                f.write(data)

        def scan36():
            lib = cclib.Library()
            lib.start()
            for _ in range(2000):
                lib.step()
            assert lib.ready
            return lib
        lib36 = scan36()
        assert set(lib36.files) == {hair, 'merged.package', 'nose.package'}, lib36.files
        assert lib36.files[hair]['groups'] == ['hair'] and lib36.files[hair]['items'] == 1 and lib36.files[hair]['colours'] == 2
        assert lib36.files['merged.package']['groups'] == ['clothes', 'skin'] and lib36.files['merged.package']['items'] == 3
        assert lib36.files['nose.package']['groups'] == ['preset']
        # The second session takes unchanged files from the saved list
        real_read, reads36 = cclib.Library._read, []
        cclib.Library._read = lambda self, full: reads36.append(full) or real_read(self, full)
        try:
            assert scan36().files == lib36.files and not reads36
        finally:
            cclib.Library._read = real_read

        class Msg36:
            def __init__(self, *v):
                self.v = v

            def ListFields(self):
                return [(None, x) for x in self.v]
        info36 = types.SimpleNamespace(
            get_all_outfits=lambda: [(0, [types.SimpleNamespace(part_ids=[1, P2]), types.SimpleNamespace(part_ids=[P1])])],
            skin_tone=10, genetic_data=Msg36([Msg36(7, 1.5)]), facial_attributes=Msg36(Msg36([11])))
        assert sorted(f for f, _ in ccworn.files_on(info36, lib36)) == sorted([hair, 'merged.package', 'nose.package'])

        def close_game36():
            """What ModuleManager.ApplyPendingUpdates does with copy and delete."""
            pend = os.path.join(sk36, '_pending_updates')
            if not os.path.exists(ccbin.pending_path()):
                return
            with open(ccbin.pending_path(), encoding='utf-8') as f:
                acts = json.load(f)['actions']
            for a in acts:
                if a['kind'] == 'copy' and os.path.exists(os.path.join(pend, a['staged'])):
                    shutil.copyfile(os.path.join(pend, a['staged']), os.path.join(sk36, a['target']))
                elif a['kind'] == 'delete' and os.path.exists(os.path.join(sk36, a['target'])):
                    os.remove(os.path.join(sk36, a['target']))
            shutil.rmtree(pend)
        started36 = []
        ccbin.start_watcher = lambda: started36.append(1)
        full36 = os.path.join(mods36, hair)
        original36 = open(full36, 'rb').read()
        # The panel's own waiting update stays in the list, before and after
        os.makedirs(os.path.dirname(ccbin.pending_path()))
        mine36 = {'kind': 'set_core_version', 'version': '9'}
        ccbin._save(ccbin.pending_path(), {'actions': [mine36]})
        assert ccbin.add([(hair, 'a'), ('merged.package', 'b')]) == 2 and started36
        assert ccbin.add([(hair, 'a')]) == 0
        assert os.path.exists(full36) and len(ccbin.waiting()) == 2 and not ccbin.binned()
        assert ccbin._pending_actions()[0] == mine36 and len(ccbin._pending_actions()) == 5
        # What the panel lists and takes off (ModuleManager.PlannedByModule and CancelPlanned)
        listed36 = [a for a in ccbin._pending_actions() if a.get('owner') == 'cc_manager' and a.get('title')]
        assert [(a['title'], a['desc']) for a in listed36] == [('头发', 'a'), ('merged', 'b')]
        ccbin._save(ccbin.pending_path(), {'actions': [a for a in ccbin._pending_actions() if a.get('item') != listed36[1]['item']]})
        assert [i['file'] for i in ccbin.waiting()] == [hair]
        ccbin.refresh()                                             # it stays off the list
        assert [i['file'] for i in ccbin.waiting()] == [hair] and len(ccbin._pending_actions()) == 3
        assert ccbin.add([('merged.package', 'b')]) == 1
        # Taking one off the list
        assert ccbin.cancel([i['id'] for i in ccbin.waiting() if i['file'] == 'merged.package']) == 1
        assert len(ccbin._pending_actions()) == 3
        close_game36()
        ccbin.refresh()
        assert not os.path.exists(full36) and os.path.exists(os.path.join(mods36, 'merged.package'))
        assert not os.path.exists(ccbin.pending_path()) and not ccbin.waiting()
        item36 = ccbin.binned()[0]
        assert os.path.isfile(os.path.join(user36, 'SimKit_RecycleBin', item36['bin'])) and ccbin.days_left(item36, time.time() + 1) == 30
        # The same CC downloaded again is a new file: it is not cleaned up a second time, and a restore keeps both
        with open(full36, 'wb') as f:
            f.write(b'new')
        ccbin.refresh()
        assert not ccbin.waiting() and len(ccbin.binned()) == 1
        assert ccbin.restore([item36['id']]) == 1 and not ccbin.binned()
        assert open(full36, 'rb').read() == b'new'
        assert open(full36[:-8] + ' (2).package', 'rb').read() == original36
        # Gone after 30 days, not before
        assert ccbin.add([(hair, 'a')]) == 1
        close_game36()
        gone36 = os.path.join(user36, 'SimKit_RecycleBin', ccbin.binned()[0]['bin'])
        import time as time36
        ccbin.refresh(now=time36.time() + 29.9 * 86400)
        assert os.path.exists(gone36)
        ccbin.refresh(now=time36.time() + 30.1 * 86400)
        assert not os.path.exists(gone36) and not ccbin.binned()
        # Cancelling everything leaves nothing for the panel to do
        ccbin.add([('merged.package', 'b')])
        ccbin.cancel([i['id'] for i in ccbin.waiting()])
        assert not os.path.exists(os.path.dirname(ccbin.pending_path()))
        # Pictures for the panel's list: from the CC file, or from the ones the game keeps; gone with the entry
        import io as io36
        from PIL import Image as Image36

        def thumb36(colour):
            """The game's format: a JPEG with the mask, a grey PNG, behind its 20-byte header."""
            jpg, png = io36.BytesIO(), io36.BytesIO()
            Image36.new('RGB', (16, 16), colour).save(jpg, 'JPEG')
            Image36.new('L', (16, 16), 128).save(png, 'PNG')
            j, p = jpg.getvalue(), png.getvalue()
            return j[:20] + b'\xff\xe0' + struct.pack('>H', len(p) + 10) + b'ALFA' + struct.pack('>I', len(p)) + p + j[20:]
        with_pic, no_pic = 'pic.package', 'nopic.package'
        package36(os.path.join(mods36, with_pic), [(ccpkg.THUMBNAIL, P2, thumb36((0, 255, 0))), (ccpkg.CASP, P1, casp36(49, 6, 1)),
                                                   (ccpkg.CASP, P2, casp36(49, 6, 1)), (ccpkg.THUMBNAIL, P1, thumb36((255, 0, 0)))], True)
        package36(os.path.join(mods36, no_pic), [(ccpkg.CASP, P3, casp36(49, 6, 1))])
        assert ccbin.add([(with_pic, 'p'), (no_pic, 'n')]) == 2
        rows36 = {a['title']: a for a in ccbin._pending_actions() if a.get('title')}
        with Image36.open(rows36['pic']['image']) as im:
            assert im.size == (16, 16) and im.convert('RGB').getpixel((8, 8))[0] > 200      # the first part's picture
        with Image36.open(rows36['pic']['image_mask']) as im:
            assert im.getpixel((8, 8)) == 128
        assert 'image' not in rows36['nopic']
        package36(os.path.join(user36, 'localthumbcache.package'), [(ccpkg.THUMBNAIL, 5, b'x'), (ccpkg.THUMBNAIL, P3, thumb36((0, 0, 255)))])
        ccbin.refresh()
        rows36 = {a['title']: a for a in ccbin._pending_actions() if a.get('title')}
        assert os.path.exists(rows36['nopic']['image']) and len(os.listdir(ccbin.preview_dir())) == 4
        ccbin.cancel([rows36['pic']['item']])
        assert len(os.listdir(ccbin.preview_dir())) == 2
        # In the bin it keeps its picture; the panel's bin list moves or deletes the file, the entry follows
        close_game36()
        ccbin.refresh()
        with open(ccbin.list_path(), encoding='utf-8') as f:
            in_bin36 = json.load(f)['items']
        assert [i['title'] for i in in_bin36] == ['nopic'] and os.path.exists(in_bin36[0]['image'])
        assert os.path.exists(in_bin36[0]['path']) and in_bin36[0]['restore_to'] == os.path.join(mods36, no_pic)
        shutil.rmtree(ccbin.preview_dir())                                      # one binned before there were pictures
        ccbin.refresh()
        assert len(os.listdir(ccbin.preview_dir())) == 2
        os.rename(in_bin36[0]['path'], in_bin36[0]['restore_to'])               # put back in the panel
        assert not ccbin.binned()
        ccbin.refresh()
        assert os.path.exists(os.path.join(mods36, no_pic)) and not ccbin.waiting()
        assert ccbin.add([(no_pic, 'n')]) == 1
        close_game36()
        os.remove(ccbin._binned(ccbin.binned()[0]))                             # deleted for good in the panel
        ccbin.refresh()
        assert not os.path.exists(os.path.join(mods36, no_pic))
        assert not os.listdir(ccbin.preview_dir()) and not ccbin.waiting()
        assert ccpkg.split_picture(b'nonsense') is None
        # An unreadable list stops the change instead of losing track of the bin
        with open(ccbin.list_path(), 'w') as f:
            f.write('{')
        try:
            ccbin.add([('merged.package', 'b')])
            raise AssertionError('added with an unreadable list')
        except ValueError:
            pass
    finally:
        paths._base, ccbin.start_watcher = base36, saved_watcher
        shutil.rmtree(tmp36, ignore_errors=True)
    # The panel's button opens the window once, for the selected Sim; one left from before the game started is ignored
    def cc_button_36():
        import json as js
        fakes = {}
        for name, attrs in (('interactions.base.immediate_interaction', {'ImmediateSuperInteraction': object}),
                            ('event_testing.results', {'TestResult': object}),
                            ('sims4.localization', {'LocalizationHelperTuning': object}),
                            ('simkit_cc_manager.menu', {})):
            fakes[name] = types.ModuleType(name)
            fakes[name].__dict__.update(attrs)
        opened = []
        fakes['simkit_cc_manager.menu'].open_menu = opened.append
        kept = {n: sys.modules.get(n) for n in list(fakes) + ['simkit_cc_manager.pie']}
        sys.modules.pop('simkit_cc_manager.pie', None)
        sys.modules.update(fakes)
        import simkit_cc_manager as ccmod
        ccmod.menu = fakes['simkit_cc_manager.menu']
        folder, base, sim = tempfile.mkdtemp(), paths._base, game.active_sim
        try:
            from simkit_cc_manager import pie as ccpie
            paths._base = folder
            game.active_sim = lambda: types.SimpleNamespace(sim_info='S')
            with open(os.path.join(PROJ, 'modules', 'cc_manager', 'module.json'), encoding='utf-8') as f:
                name = next(i['file'] for i in js.load(f)['schema'] if i['type'] == 'button')
            open(os.path.join(folder, name), 'w').close()
            ccpie.forget_request()
            ccpie.poll_request()
            assert not opened
            open(os.path.join(folder, name), 'w').close()
            ccpie.poll_request()
            ccpie.poll_request()
            assert opened == ['S'] and not os.listdir(folder)
        finally:
            paths._base, game.active_sim = base, sim
            shutil.rmtree(folder, ignore_errors=True)
            for n, m in kept.items():
                sys.modules.pop(n, None)
                if m is not None:
                    sys.modules[n] = m
    cc_button_36()

    # Choosing files: the window's tick never waits for its own count, and two files with the same part stay apart
    def cc_pick_36():
        import importlib
        sys.modules.pop('simkit_cc_manager.menu', None)
        ccmenu = importlib.import_module('simkit_cc_manager.menu')
        shown = []

        class Dialog:
            UiObjectPickerObjectPickerType = types.SimpleNamespace(OBJECT=1)

            @classmethod
            def TunableFactory(cls):
                return types.SimpleNamespace(default=lambda sim, **k: cls(k))

            def __init__(self, k):
                self.k, self.rows, self.accepted, self.picked_results, self.parts = k, [], True, [], []
                shown.append(self)

            add_row = lambda self, row: self.rows.append(row)
            add_listener = lambda self, fn: setattr(self, 'fn', fn)
            show_dialog = lambda self: None
            get_result_tags = lambda self: [r.tag for r in self.rows if r.option_id in self.picked_results]
            get_result_definitions_and_counts = lambda self: (self.parts, [])

        fake = types.ModuleType('ui.ui_dialog_picker')
        fake.UiObjectPicker, fake.ObjectPickerRow = Dialog, lambda **k: types.SimpleNamespace(**k)
        sv, had, text = sys.modules['services'], {n: sys.modules.get(n) for n in ('ui', 'ui.ui_dialog_picker')}, ccmenu._text
        had_cm = getattr(sv, 'client_manager', None)
        sys.modules['ui'], sys.modules['ui.ui_dialog_picker'] = types.ModuleType('ui'), fake
        sv.client_manager = lambda: types.SimpleNamespace(get_first_client=lambda: types.SimpleNamespace(active_sim='A'))
        ccmenu._text = lambda t: t
        try:
            info, got = types.SimpleNamespace(gender=0x1000, id=5), []
            rows = [('a.package', 'a', '', 77, 0), ('b.package', 'b', '', 77, 0), ('c.package', 'c', '', None, 0)]
            ccmenu.pick('t', '', rows, got.append, info, many=True)
            d = shown[-1]
            assert d.k['min_selectable'] == 0 and d.k['max_selectable'] == 3
            for picked, parts, want in (([1], [], ['a.package']), ([], [77], ['a.package']), ([1], [77], ['a.package']),
                                        ([2], [], ['b.package']), ([3], [], ['c.package']), ([1, 3], [], ['a.package', 'c.package'])):
                d.picked_results, d.parts = picked, parts
                d.fn(d)
                assert got.pop() == want and not got, (picked, parts)
            d.picked_results, d.parts = [], []
            d.fn(d)                                     # nothing ticked: nothing happens
            assert got == []
            ccmenu.pick('t', '', rows, got.append, info)
            assert shown[-1].k['min_selectable'] == 1 and shown[-1].k['max_selectable'] == 1
        finally:
            ccmenu._text = text
            if had_cm is None:
                del sv.client_manager
            else:
                sv.client_manager = had_cm
            for n, m in had.items():
                sys.modules.pop(n, None)
                if m is not None:
                    sys.modules[n] = m
    cc_pick_36()
    # The click option's package holds the interaction the script looks for
    with open(os.path.join(PROJ, 'modules', 'cc_manager', 'SimKit_CCManager.package'), 'rb') as f:
        idx36 = ccpkg.read_index(f)
        f.seek(idx36[0][2])
        xml36 = f.read(idx36[0][3]).decode('utf-8')
    assert len(idx36) == 1 and idx36[0][:2] == (0xE882D22F, 0xB4E2A91C7D3F5082) and 's="{}"'.format(0xB4E2A91C7D3F5082) in xml36

    # Every release file the catalog points at gets a copy for jsDelivr
    import mirror_files
    base37 = 'https://github.com/tnagtoc/SimKit/releases/download/'
    assert mirror_files.released_files(json.dumps({'a': base37 + 'v1/x.zip', 'p': base37 + 'v1/P.exe', 'b': [{'icon_url': base37 + 'v2/y.png'}], 'repo': 'https://github.com/tnagtoc/SimKit'})) == {
        'v1': {'x.zip': base37 + 'v1/x.zip'}, 'v2': {'y.png': base37 + 'v2/y.png'}}

    print('ALL SIMKIT TESTS PASSED!')


if __name__ == '__main__':
    run_tests()

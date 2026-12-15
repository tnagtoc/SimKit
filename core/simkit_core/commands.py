"""Cheat console commands for SimKit Core."""
import sims4.commands


@sims4.commands.Command('simkit.menu', command_type=sims4.commands.CommandType.Live)
def simkit_menu(_connection=None):
    from simkit_core import external_ui
    external_ui.open_panel()


@sims4.commands.Command('sched.menu', command_type=sims4.commands.CommandType.Live)
def sched_menu_alias(_connection=None):
    from simkit_core import external_ui
    external_ui.open_panel()


@sims4.commands.Command('simkit.reload', command_type=sims4.commands.CommandType.Live)
def simkit_reload(_connection=None):
    from simkit_core import registry
    registry.on_zone_loaded()

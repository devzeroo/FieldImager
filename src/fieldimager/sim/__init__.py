"""Simulation backend (SDD FR-022).

With ``FIELDIMAGER_SIM=1`` (or ``fieldimagerd --sim``) the daemon uses
``SimBackend``: simulated ports, devices, power, temperature and clock driven
by a scenario file (``sim/scenarios/*.toml``) and by ``sim_*`` commands from the
UI's simulation drawer. Nothing touches real devices.
"""

"""US builders not yet ported to New Zealand (kept for the milestone that ports each one).

Builder discovery (pipeline/build/__init__.py) imports only the top-level modules of pipeline/build, and this
package's __init__ has no build(), so nothing here runs in `pipeline build` and no check() here runs in
`pipeline check`. Each module still reads the US interims (acs_*, bea_gdp, census_boundaries, ...), so it cannot
build until it is ported. When one is ported (PORT_PLAN §5.8–5.15: disasters/citizens/districts/resources/
infrastructure/trade/defence/wonders M5), move it back up a level, fix its relative imports (one dot fewer) and
replace the placeholder builder of the same name, if any (resources.py). lenses.py and counties.py (→ tas.py) were
ported in M4.

Their unit tests import them from here (tests/test_citizens.py, test_districts.py, ...).
"""

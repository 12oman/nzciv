"""2023 Census totals by topic, by SA2 (and a small SA1 subset), from Stats NZ's keyless ArcGIS Online services.

One source, ``census23`` (it replaces the US ACS role). Stats NZ publishes "2023 Census totals by topic" as
FeatureServer layers in its StatsNZGeospatial organisation (CC BY 4.0), one row per 2023 area and one ``VAR_*`` field per
(topic, category, census year). The non-clipped layers are used:

* individuals part 1  ``2023_Census_totals_by_topic_for_individuals_by_SA2/FeatureServer/1``  (``VAR_1_*``)
* individuals part 2  ``2023_Census_totals_by_topic_for_individuals_by_SA2/FeatureServer/3``  (``VAR_2_*``)
* dwellings           ``2023_Census_totals_by_topic_for_dwellings_by_SA2/FeatureServer/1``    (``VAR_3_*``)
* households          ``2023_Census_totals_by_topic_for_households_by_SA2/FeatureServer/1``   (``VAR_4_*``)
* SA1 subset          ``2023_Census_totals_by_topic_for_individuals_by_SA1/FeatureServer/{1,3}`` (``SA1_VARS``)

``VARS`` below lists every kept field with its exact source name and meaning (the analogue of ACS table/line ids).
Each entry is (field, topic, universe, census year, measure, category); the field's alias in the layer metadata
must read exactly ``Subject pop: <UNIVERSES[universe]>, Year: <year>, Measure: <measure>, Var1: <category>``, and
process() fails if any alias differs, so the table cannot drift from what Stats NZ publishes.

The usually resident population is kept for 2018 and 2023 (``VAR_1_2``, ``VAR_1_3``): both are published on the 2023
SA2 boundaries, which is what like-for-like growth needs (DECISIONS D5.10). Everything else is 2023.

Confidentiality (from the layers' description, checked in the data): counts are fixed-randomly rounded to base 3,
counts under 6 are suppressed, and medians and means come from unrounded data with noise added, suppressed under 6
units. ``-999`` (confidential) and ``-997`` (not available) become ``None``, never 0, and are counted per field in
``suppressed``. Use the "Total stated" category as a percentage denominator. Sums of SA2 counts to bigger areas are
approximate (≈: rounding noise), and medians cannot be aggregated: published medians for bigger areas come only from
``place_summaries`` (DECISIONS D5.9). The SA2 medians here are published SA2 values and may be used only as SA2 values.

Areas are 2023 SA2s (2,395 rows, including inlets and oceanic SA2s, which have no residents) and 2023 SA1s; the
statsnz_concordance uses 2026 codes, so builders should match codes and report the ones that differ.
"""

from __future__ import annotations

import urllib.parse
from collections import Counter

from ..core.source import SourceInfo
from .statsnz_boundaries import HOST, _ArcGISSource

HOMEPAGE = "https://www.stats.govt.nz/2023-census/"
LICENCE = "CC BY 4.0 (Stats NZ, Tatauranga Aotearoa)"
ATTRIB = "Stats NZ (Tatauranga Aotearoa), via its StatsNZGeospatial ArcGIS Online services"

NZ_CURP_2023 = 4993923  # published 2023 Census usually resident population count of New Zealand
NZ_CURP_2018 = 4699755  # published 2018 Census usually resident population count of New Zealand
CONFIDENTIAL, NOT_AVAILABLE = -999, -997

UNIVERSES = {
    "curp": "Census usually resident population count",
    "curp15": "Census usually resident population count aged 15 years and over",
    "emp15": "Employed census usually resident population count aged 15 years and over",
    "hh": "Households in occupied private dwellings",
    "hh_rented": "Households in rented occupied private dwellings",
    "opd": "Occupied private dwellings",
    "dwellings": "Dwellings",
}

# (field, topic, universe, census year, measure, category). Measure is Count unless stated (Median, Mean).
VARS = [
    # population
    ('VAR_1_2', 'population', 'curp', 2018, 'Count', 'Census usually resident population count (Total)'),
    ('VAR_1_3', 'population', 'curp', 2023, 'Count', 'Census usually resident population count (Total)'),
    # age
    ('VAR_1_49', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 0-4 years)'),
    ('VAR_1_50', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 5-9 years)'),
    ('VAR_1_51', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 10-14 years)'),
    ('VAR_1_52', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 15-19 years)'),
    ('VAR_1_53', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 20-24 years)'),
    ('VAR_1_54', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 25-29 years)'),
    ('VAR_1_55', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 30-34 years)'),
    ('VAR_1_56', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 35-39 years)'),
    ('VAR_1_57', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 40-44 years)'),
    ('VAR_1_58', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 45-49 years)'),
    ('VAR_1_59', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 50-54 years)'),
    ('VAR_1_60', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 55-59 years)'),
    ('VAR_1_61', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 60-64 years)'),
    ('VAR_1_62', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 65-69 years)'),
    ('VAR_1_63', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 70-74 years)'),
    ('VAR_1_64', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 75-79 years)'),
    ('VAR_1_65', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 80-84 years)'),
    ('VAR_1_66', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 85-89 years)'),
    ('VAR_1_67', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - 90 years and over)'),
    ('VAR_1_68', 'age', 'curp', 2023, 'Count', 'Age (5-year groups - Total)'),
    ('VAR_1_69', 'age', 'curp', 2023, 'Median', 'Age (Median)'),
    # age_lifecycle
    ('VAR_1_80', 'age_lifecycle', 'curp', 2023, 'Count', 'Age (life cycle groups - Under 15 years)'),
    ('VAR_1_81', 'age_lifecycle', 'curp', 2023, 'Count', 'Age (life cycle groups - 15-29 years)'),
    ('VAR_1_82', 'age_lifecycle', 'curp', 2023, 'Count', 'Age (life cycle groups - 30-64 years)'),
    ('VAR_1_83', 'age_lifecycle', 'curp', 2023, 'Count', 'Age (life cycle groups - 65 years and over)'),
    ('VAR_1_84', 'age_lifecycle', 'curp', 2023, 'Count', 'Age (life cycle groups - Total)'),
    # birthplace
    ('VAR_1_95', 'birthplace', 'curp', 2023, 'Count', 'Birthplace (NZ born)'),
    ('VAR_1_96', 'birthplace', 'curp', 2023, 'Count', 'Birthplace (Overseas born)'),
    ('VAR_1_97', 'birthplace', 'curp', 2023, 'Count', 'Birthplace (Not elsewhere included)'),
    ('VAR_1_98', 'birthplace', 'curp', 2023, 'Count', 'Birthplace (Total)'),
    ('VAR_1_99', 'birthplace', 'curp', 2023, 'Count', 'Birthplace (Total stated)'),
    # birthplace_area
    ('VAR_1_124', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - New Zealand)'),
    ('VAR_1_125', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Australia)'),
    ('VAR_1_126', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Pacific Islands)'),
    ('VAR_1_127', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - United Kingdom and Ireland)'),
    ('VAR_1_128', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Europe (excl United Kingdom and Ireland))'),
    ('VAR_1_129', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - North America)'),
    ('VAR_1_130', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Asia)'),
    ('VAR_1_131', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Middle East and Africa)'),
    ('VAR_1_132', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Other)'),
    ('VAR_1_133', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Not elsewhere included)'),
    ('VAR_1_134', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Total)'),
    ('VAR_1_135', 'birthplace_area', 'curp', 2023, 'Count', 'Birthplace (broad geographic areas - Total stated)'),
    # maori_descent
    ('VAR_1_181', 'maori_descent', 'curp', 2023, 'Count', 'Māori descent indicator (Māori descent)'),
    ('VAR_1_182', 'maori_descent', 'curp', 2023, 'Count', 'Māori descent indicator (No Māori descent)'),
    ('VAR_1_183', 'maori_descent', 'curp', 2023, 'Count', "Māori descent indicator (Don't know)"),
    ('VAR_1_184', 'maori_descent', 'curp', 2023, 'Count', 'Māori descent indicator (Not elsewhere included)'),
    ('VAR_1_185', 'maori_descent', 'curp', 2023, 'Count', 'Māori descent indicator (Total)'),
    ('VAR_1_186', 'maori_descent', 'curp', 2023, 'Count', 'Māori descent indicator (Total stated)'),
    # languages
    ('VAR_1_205', 'languages', 'curp', 2023, 'Count', 'Languages spoken (English)'),
    ('VAR_1_206', 'languages', 'curp', 2023, 'Count', 'Languages spoken (Māori)'),
    ('VAR_1_207', 'languages', 'curp', 2023, 'Count', 'Languages spoken (Samoan)'),
    ('VAR_1_208', 'languages', 'curp', 2023, 'Count', 'Languages spoken (New Zealand Sign Language)'),
    ('VAR_1_209', 'languages', 'curp', 2023, 'Count', 'Languages spoken (Other)'),
    ('VAR_1_210', 'languages', 'curp', 2023, 'Count', 'Languages spoken (None (eg too young to talk))'),
    ('VAR_1_211', 'languages', 'curp', 2023, 'Count', 'Languages spoken (Not elsewhere included)'),
    ('VAR_1_212', 'languages', 'curp', 2023, 'Count', 'Languages spoken (Total)'),
    ('VAR_1_213', 'languages', 'curp', 2023, 'Count', 'Languages spoken (Total stated)'),
    # gender
    ('VAR_1_270', 'gender', 'curp', 2023, 'Count', 'Gender (Male / Tāne)'),
    ('VAR_1_271', 'gender', 'curp', 2023, 'Count', 'Gender (Female / Wahine)'),
    ('VAR_1_272', 'gender', 'curp', 2023, 'Count', 'Gender (Another gender / He ira kē anō)'),
    ('VAR_1_273', 'gender', 'curp', 2023, 'Count', 'Gender (Total)'),
    # religion
    ('VAR_1_403', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (No Religion)'),
    ('VAR_1_404', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Buddhism)'),
    ('VAR_1_405', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Christian)'),
    ('VAR_1_406', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Hinduism)'),
    ('VAR_1_407', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Islam)'),
    ('VAR_1_408', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Judaism)'),
    ('VAR_1_409', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Māori Religions, Beliefs and Philosophies)'),
    ('VAR_1_410', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Spiritualism and New Age Religions)'),
    ('VAR_1_411', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Other Religions, Beliefs and Philosophies)'),
    ('VAR_1_412', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Object to answering)'),
    ('VAR_1_413', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Residual Categories)'),
    ('VAR_1_414', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Total)'),
    ('VAR_1_415', 'religion', 'curp', 2023, 'Count', 'Religious affiliation (Total stated)'),
    # years_at_residence
    ('VAR_2_92', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (0 years)'),
    ('VAR_2_93', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (1-4 years)'),
    ('VAR_2_94', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (5-9 years)'),
    ('VAR_2_95', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (10-14 years)'),
    ('VAR_2_96', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (15-29 years)'),
    ('VAR_2_97', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (30 years or more)'),
    ('VAR_2_98', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (Not elsewhere included)'),
    ('VAR_2_99', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (Total)'),
    ('VAR_2_100', 'years_at_residence', 'curp', 2023, 'Count', 'Years at usual residence (Total stated)'),
    ('VAR_2_101', 'years_at_residence', 'curp', 2023, 'Mean', 'Years at usual residence (Average)'),
    # qualification
    ('VAR_2_238', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (No qualification)'),
    ('VAR_2_239', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Level 1 certificate)'),
    ('VAR_2_240', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Level 2 certificate)'),
    ('VAR_2_241', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Level 3 certificate)'),
    ('VAR_2_242', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Level 4 certificate)'),
    ('VAR_2_243', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Level 5 diploma)'),
    ('VAR_2_244', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Level 6 diploma)'),
    ('VAR_2_245', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Bachelor degree and Level 7 qualification)'),
    ('VAR_2_246', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Post-graduate and honours degrees)'),
    ('VAR_2_247', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Masters degree)'),
    ('VAR_2_248', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Doctorate degree)'),
    ('VAR_2_249', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Overseas secondary school qualification)'),
    ('VAR_2_250', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Not elsewhere included)'),
    ('VAR_2_251', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Total)'),
    ('VAR_2_252', 'qualification', 'curp15', 2023, 'Count', 'Highest qualification (Total stated)'),
    # personal_income
    ('VAR_2_404', 'personal_income', 'curp15', 2023, 'Median', 'Total personal income (Median ($))'),
    ('VAR_2_405', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income ($10,000 or less)'),
    ('VAR_2_406', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income ($10,001-$20,000)'),
    ('VAR_2_407', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income ($20,001-$30,000)'),
    ('VAR_2_408', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income ($30,001-$50,000)'),
    ('VAR_2_409', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income ($50,001-$70,000)'),
    ('VAR_2_410', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income ($70,001-$100,000)'),
    ('VAR_2_411', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income ($100,001 or more)'),
    ('VAR_2_412', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income (Not stated)'),
    ('VAR_2_413', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income (Total)'),
    ('VAR_2_414', 'personal_income', 'curp15', 2023, 'Count', 'Total personal income (Total stated)'),
    # labour_force
    ('VAR_2_429', 'labour_force', 'curp15', 2023, 'Count', 'Work and labour force status (Employed Full-time)'),
    ('VAR_2_430', 'labour_force', 'curp15', 2023, 'Count', 'Work and labour force status (Employed Part-time)'),
    ('VAR_2_431', 'labour_force', 'curp15', 2023, 'Count', 'Work and labour force status (Unemployed)'),
    ('VAR_2_432', 'labour_force', 'curp15', 2023, 'Count', 'Work and labour force status (Not in the Labour Force)'),
    ('VAR_2_433', 'labour_force', 'curp15', 2023, 'Count', 'Work and labour force status (Work and Labour Force Status Unidentifiable)'),
    ('VAR_2_434', 'labour_force', 'curp15', 2023, 'Count', 'Work and labour force status (Total)'),
    ('VAR_2_435', 'labour_force', 'curp15', 2023, 'Count', 'Work and labour force status (Total stated)'),
    # industry
    ('VAR_2_591', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Agriculture, Forestry and Fishing)'),
    ('VAR_2_592', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Mining)'),
    ('VAR_2_593', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Manufacturing)'),
    ('VAR_2_594', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Electricity, Gas, Water and Waste Services)'),
    ('VAR_2_595', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Construction)'),
    ('VAR_2_596', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Wholesale Trade)'),
    ('VAR_2_597', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Retail Trade)'),
    ('VAR_2_598', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Accommodation and Food Services)'),
    ('VAR_2_599', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Transport, Postal and Warehousing)'),
    ('VAR_2_600', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Information Media and Telecommunications)'),
    ('VAR_2_601', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Financial and Insurance Services)'),
    ('VAR_2_602', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Rental, Hiring and Real Estate Services)'),
    ('VAR_2_603', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Professional, Scientific and Technical Services)'),
    ('VAR_2_604', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Administrative and Support Services)'),
    ('VAR_2_605', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Public Administration and Safety)'),
    ('VAR_2_606', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Education and Training)'),
    ('VAR_2_607', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Health Care and Social Assistance)'),
    ('VAR_2_608', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Arts and Recreation Services)'),
    ('VAR_2_609', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Other Services)'),
    ('VAR_2_610', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Not Elsewhere Included)'),
    ('VAR_2_611', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Total)'),
    ('VAR_2_612', 'industry', 'emp15', 2023, 'Count', 'Industry, by usual residence address (Total stated)'),
    # occupation
    ('VAR_2_701', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Managers)'),
    ('VAR_2_702', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Professionals)'),
    ('VAR_2_703', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Technicians and Trades Workers)'),
    ('VAR_2_704', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Community and Personal Service Workers)'),
    ('VAR_2_705', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Clerical and Administrative Workers)'),
    ('VAR_2_706', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Sales Workers)'),
    ('VAR_2_707', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Machinery Operators and Drivers)'),
    ('VAR_2_708', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Labourers)'),
    ('VAR_2_709', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Residual Categories (Operational Codes only))'),
    ('VAR_2_710', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Total)'),
    ('VAR_2_711', 'occupation', 'emp15', 2023, 'Count', 'Occupation, by usual residence address (Total stated)'),
    # travel_to_work
    ('VAR_2_773', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Work at home)'),
    ('VAR_2_774', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Did not go to work today)'),
    ('VAR_2_775', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Drive a private car, truck or van)'),
    ('VAR_2_776', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Drive a company car, truck or van)'),
    ('VAR_2_777', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Passenger in a car, truck, van or company bus)'),
    ('VAR_2_778', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Public bus)'),
    ('VAR_2_779', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Train)'),
    ('VAR_2_780', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Bicycle)'),
    ('VAR_2_781', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Walk or jog)'),
    ('VAR_2_782', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Ferry)'),
    ('VAR_2_783', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Other)'),
    ('VAR_2_784', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Not elsewhere included)'),
    ('VAR_2_785', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Total)'),
    ('VAR_2_786', 'travel_to_work', 'emp15', 2023, 'Count', 'Main means of travel to work, by usual residence address (Total stated)'),
    # households
    ('VAR_4_3', 'households', 'hh', 2023, 'Count', 'Count of households in occupied private dwellings (Total)'),
    # telecommunication
    ('VAR_4_20', 'telecommunication', 'hh', 2023, 'Count', 'Access to telecommunication systems (No access to telecommunication systems)'),
    ('VAR_4_21', 'telecommunication', 'hh', 2023, 'Count', 'Access to telecommunication systems (Access to a cellphone/mobile phone)'),
    ('VAR_4_22', 'telecommunication', 'hh', 2023, 'Count', 'Access to telecommunication systems (Access to a telephone)'),
    ('VAR_4_23', 'telecommunication', 'hh', 2023, 'Count', 'Access to telecommunication systems (Access to a fax machine)'),
    ('VAR_4_24', 'telecommunication', 'hh', 2023, 'Count', 'Access to telecommunication systems (Access to the internet)'),
    ('VAR_4_25', 'telecommunication', 'hh', 2023, 'Count', 'Access to telecommunication systems (Not Elsewhere Included)'),
    ('VAR_4_26', 'telecommunication', 'hh', 2023, 'Count', 'Access to telecommunication systems (Total)'),
    ('VAR_4_27', 'telecommunication', 'hh', 2023, 'Count', 'Access to telecommunication systems (Total stated)'),
    # vehicles
    ('VAR_4_136', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (No motor vehicle)'),
    ('VAR_4_137', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (One motor vehicle)'),
    ('VAR_4_138', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (Two motor vehicles)'),
    ('VAR_4_139', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (Three motor vehicles)'),
    ('VAR_4_140', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (Four motor vehicles)'),
    ('VAR_4_141', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (Five or more motor vehicles)'),
    ('VAR_4_142', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (Not Elsewhere Included)'),
    ('VAR_4_143', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (Total)'),
    ('VAR_4_144', 'vehicles', 'hh', 2023, 'Count', 'Number of motor vehicles (Total stated)'),
    # tenure
    ('VAR_4_184', 'tenure', 'hh', 2023, 'Count', 'Tenure of household (Dwelling owned or partly owned)'),
    ('VAR_4_185', 'tenure', 'hh', 2023, 'Count', 'Tenure of household (Dwelling not owned and not held in a family trust)'),
    ('VAR_4_186', 'tenure', 'hh', 2023, 'Count', 'Tenure of household (Dwelling held in a family trust)'),
    ('VAR_4_187', 'tenure', 'hh', 2023, 'Count', 'Tenure of household (Not elsewhere included)'),
    ('VAR_4_188', 'tenure', 'hh', 2023, 'Count', 'Tenure of household (Total)'),
    ('VAR_4_189', 'tenure', 'hh', 2023, 'Count', 'Tenure of household (Total stated)'),
    # household_income
    ('VAR_4_214', 'household_income', 'hh', 2023, 'Count', 'Total household income ($20,000 or less)'),
    ('VAR_4_215', 'household_income', 'hh', 2023, 'Count', 'Total household income ($20,001-$30,000)'),
    ('VAR_4_216', 'household_income', 'hh', 2023, 'Count', 'Total household income ($30,001-$50,000)'),
    ('VAR_4_217', 'household_income', 'hh', 2023, 'Count', 'Total household income ($50,001-$70,000)'),
    ('VAR_4_218', 'household_income', 'hh', 2023, 'Count', 'Total household income ($70,001-$100,000)'),
    ('VAR_4_219', 'household_income', 'hh', 2023, 'Count', 'Total household income ($100,001-$150,000)'),
    ('VAR_4_220', 'household_income', 'hh', 2023, 'Count', 'Total household income ($150,001-$200,000)'),
    ('VAR_4_221', 'household_income', 'hh', 2023, 'Count', 'Total household income ($200,001 or more)'),
    ('VAR_4_222', 'household_income', 'hh', 2023, 'Count', 'Total household income (Not stated)'),
    ('VAR_4_223', 'household_income', 'hh', 2023, 'Count', 'Total household income (Total)'),
    ('VAR_4_224', 'household_income', 'hh', 2023, 'Count', 'Total household income (Total stated)'),
    ('VAR_4_225', 'household_income', 'hh', 2023, 'Median', 'Total household income (Median ($))'),
    # rent
    ('VAR_4_250', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household (Under $200)'),
    ('VAR_4_251', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household ($200 - $299)'),
    ('VAR_4_252', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household ($300 - $399)'),
    ('VAR_4_253', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household ($400 - $499)'),
    ('VAR_4_254', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household ($500 - $599)'),
    ('VAR_4_255', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household ($600 - $699)'),
    ('VAR_4_256', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household ($700 - $799)'),
    ('VAR_4_257', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household ($800 and over)'),
    ('VAR_4_258', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household (Not elsewhere included)'),
    ('VAR_4_259', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household (Total)'),
    ('VAR_4_260', 'rent', 'hh_rented', 2023, 'Count', 'Weekly rent paid by household (Total stated)'),
    ('VAR_4_261', 'rent', 'hh_rented', 2023, 'Median', 'Weekly rent paid by household (Median ($))'),
    # dwelling_occupancy
    ('VAR_3_54', 'dwelling_occupancy', 'dwellings', 2023, 'Count', 'Dwelling occupancy status (Occupied Dwelling)'),
    ('VAR_3_55', 'dwelling_occupancy', 'dwellings', 2023, 'Count', 'Dwelling occupancy status (Unoccupied Dwelling)'),
    ('VAR_3_56', 'dwelling_occupancy', 'dwellings', 2023, 'Count', 'Dwelling occupancy status (Residents Away)'),
    ('VAR_3_57', 'dwelling_occupancy', 'dwellings', 2023, 'Count', 'Dwelling occupancy status (Empty Dwelling)'),
    ('VAR_3_58', 'dwelling_occupancy', 'dwellings', 2023, 'Count', 'Dwelling occupancy status (Dwelling Under Construction)'),
    ('VAR_3_59', 'dwelling_occupancy', 'dwellings', 2023, 'Count', 'Dwelling occupancy status (Total)'),
    # dampness
    ('VAR_3_29', 'dampness', 'opd', 2023, 'Count', 'Dwelling dampness (Always damp)'),
    ('VAR_3_30', 'dampness', 'opd', 2023, 'Count', 'Dwelling dampness (Sometimes damp)'),
    ('VAR_3_31', 'dampness', 'opd', 2023, 'Count', 'Dwelling dampness (Not damp)'),
    ('VAR_3_32', 'dampness', 'opd', 2023, 'Count', 'Dwelling dampness (Not elsewhere included)'),
    ('VAR_3_33', 'dampness', 'opd', 2023, 'Count', 'Dwelling dampness (Total)'),
    ('VAR_3_34', 'dampness', 'opd', 2023, 'Count', 'Dwelling dampness (Total stated)'),
]

VAR_INFO = {v[0]: {"topic": v[1], "universe": v[2], "year": v[3], "measure": v[4], "label": v[5]} for v in VARS}

# The SA1 subset: population (2018, 2023), labour force status and industry by usual residence, enough for FUA
# populations, employment and worker yields summed over SA1s (DATA_CONTRACTS cities.json).
SA1_VARS = (["VAR_1_2", "VAR_1_3"] + [f"VAR_2_{n}" for n in range(429, 436)]
            + [f"VAR_2_{n}" for n in range(591, 613)])

SVC = "2023_Census_totals_by_topic_for_{}/FeatureServer/{}"
LAYERS_SA2 = {  # layer key: (service path, VAR_ prefix)
    "sa2_ind1": (SVC.format("individuals_by_SA2", 1), "VAR_1_"),
    "sa2_ind2": (SVC.format("individuals_by_SA2", 3), "VAR_2_"),
    "sa2_dw": (SVC.format("dwellings_by_SA2", 1), "VAR_3_"),
    "sa2_hh": (SVC.format("households_by_SA2", 1), "VAR_4_"),
}
LAYERS_SA1 = {
    "sa1_ind1": (SVC.format("individuals_by_SA1", 1), "VAR_1_"),
    "sa1_ind2": (SVC.format("individuals_by_SA1", 3), "VAR_2_"),
}
SA2_CODE, SA2_NAME, SA1_CODE = "SA22023_V1_00", "SA22023_V1_00_NAME", "SA12023_V1_00"
PAGE = 2000  # the services' maxRecordCount


def _params(code_field: str, fields: list[str], extra: list[str] = ()) -> dict:
    return {
        "where": "1=1",
        "outFields": ",".join([code_field, *extra, *fields]),
        "returnGeometry": "false",
        "orderByFields": code_field,
    }


def _layer_spec(layers: dict, vars_: list[str], code_field: str, name_field: str | None) -> dict:
    out = {}
    for key, (service, prefix) in layers.items():
        fields = [v for v in vars_ if v.startswith(prefix)]
        extra = [name_field] if name_field and prefix == "VAR_1_" else []
        out[key] = (service, _params(code_field, fields, extra), PAGE)
    return out


SA2_VARS = [v[0] for v in VARS]
LAYERS = {**_layer_spec(LAYERS_SA2, SA2_VARS, SA2_CODE, SA2_NAME), **_layer_spec(LAYERS_SA1, SA1_VARS, SA1_CODE, None)}


# --- pure helpers (unit-tested) --------------------------------------------------------


def expected_alias(var: str) -> str:
    i = VAR_INFO[var]
    return f"Subject pop: {UNIVERSES[i['universe']]}, Year: {i['year']}, Measure: {i['measure']}, Var1: {i['label']}"


def check_aliases(layer_json: dict, vars_: list[str]) -> list[str]:
    """Problems (missing field, alias differs from VARS) for the given fields in one layer's metadata."""
    aliases = {f["name"]: f.get("alias") for f in layer_json.get("fields") or []}
    bad = []
    for v in vars_:
        if v not in aliases:
            bad.append(f"{v}: not in layer")
        elif aliases[v] != expected_alias(v):
            bad.append(f"{v}: alias {aliases[v]!r} != {expected_alias(v)!r}")
    return bad


def value(v, tally: Counter | None = None, var: str = ""):
    """A published value: -999 (confidential) and -997 (not available) → None and tallied as
    tally[(var, "confidential" | "not_available")]; a missing value (null) → None, tallied as "missing".
    Whole floats become ints."""
    if v is None or v == "":
        kind = "missing"
    elif v == CONFIDENTIAL or v == str(CONFIDENTIAL):
        kind = "confidential"
    elif v == NOT_AVAILABLE or v == str(NOT_AVAILABLE):
        kind = "not_available"
    else:
        f = float(v)
        return int(f) if f.is_integer() else round(f, 2)
    if tally is not None:
        tally[(var, kind)] += 1
    return None


def merge_rows(layers: list[list[dict]], code_field: str, cols: list[str], tally: Counter,
               name_field: str | None = None) -> tuple[dict, dict]:
    """Attribute rows from several layers of the same areas → ({code: [value per col]}, {code: name}).
    Every layer must cover the same codes; each col must come from exactly one layer."""
    rows: dict[str, list] = {}
    names: dict[str, str] = {}
    idx = {c: i for i, c in enumerate(cols)}
    seen: dict[str, int] = {}
    codes_per_layer = []
    for feats in layers:
        codes = set()
        for f in feats:
            a = f.get("attributes") or f
            code = a.get(code_field)
            if code in (None, ""):
                raise ValueError(f"row without {code_field}: {a}")
            code = str(code)
            if code in codes:
                raise ValueError(f"duplicate {code_field} {code}")
            codes.add(code)
            row = rows.setdefault(code, [None] * len(cols))
            if name_field and a.get(name_field):
                names[code] = a[name_field]
            for k, v in a.items():
                if k in idx:
                    seen[k] = seen.get(k, 0) + 1
                    row[idx[k]] = value(v, tally, k)
        codes_per_layer.append(codes)
    for i, codes in enumerate(codes_per_layer[1:], 1):
        if codes != codes_per_layer[0]:
            diff = sorted(codes ^ codes_per_layer[0])[:5]
            raise ValueError(f"layer {i} covers different areas than layer 0 (e.g. {diff})")
    missing = [c for c in cols if c not in seen]
    if missing:
        raise ValueError(f"fields not returned by any layer: {missing[:5]}")
    return {k: rows[k] for k in sorted(rows)}, {k: names[k] for k in sorted(names)}


def table(block: dict) -> dict[str, dict]:
    """{code: {VAR: value}} from a column-oriented block ({"cols": [...], "rows": {code: [...]}}) of the interim."""
    cols = block["cols"]
    return {code: dict(zip(cols, vals)) for code, vals in block["rows"].items()}


def totals(block: dict) -> dict[str, int]:
    """Σ over areas of every Count field (nulls skipped): ≈, a sum of randomly rounded counts."""
    out = {}
    for j, c in enumerate(block["cols"]):
        if VAR_INFO.get(c, {}).get("measure", "Count") != "Count":
            continue
        out[c] = sum(r[j] for r in block["rows"].values() if r[j] is not None)
    return out


def suppressed(tally: Counter) -> dict:
    by_kind = Counter()
    by_var: dict[str, dict] = {}
    for (var, kind), n in sorted(tally.items()):
        by_kind[kind] += n
        by_var.setdefault(var, {})[kind] = n
    return {"total": sum(by_kind.values()), "by_kind": dict(sorted(by_kind.items())), "by_var": by_var}


class Census23(_ArcGISSource):
    info = SourceInfo(
        id="census23",
        title="2023 Census totals by topic (SA2, SA1)",
        publisher=ATTRIB,
        homepage=HOMEPAGE,
        license=LICENCE,
        description="Stats NZ's 2023 Census totals by topic for every 2023 statistical area 2 (and a few topics for "
        "every SA1): usually resident population in 2018 and 2023 on 2023 boundaries, age, birthplace, Māori descent, "
        "languages, gender, religious affiliation, years at usual residence, highest qualification, personal income, "
        "work and labour force status, industry (ANZSIC06 division) and occupation (ANZSCO major group) of employed "
        "residents, main means of travel to work, households and their internet access, motor vehicles, tenure, "
        "household income and weekly rent, and dwelling occupancy. Counts are randomly rounded to base 3 and small "
        "counts are suppressed (null).",
        used_for=["City and region population, employment and worker yields", "Growth 2018 to 2023 (2023 SA2s)",
                  "Lenses", "Citizens"],
    )

    LAYERS = LAYERS

    @staticmethod
    def _url(service: str, params: dict | None = None, *, query: bool = True) -> str:
        base = f"{HOST}/{service}"
        return (base + "/query?" if query else base + "?") + urllib.parse.urlencode(params or {"f": "json"})

    def _block(self, layers: dict, vars_: list[str], code_field: str, name_field: str | None,
               files: list, edited: dict) -> tuple[dict, dict, Counter]:
        feats_by_layer = []
        for key, (_, prefix) in layers.items():
            meta = self._json(f"{key}/layer.json") or {}
            bad = check_aliases(meta, [v for v in vars_ if v.startswith(prefix)])
            if bad:
                raise RuntimeError(f"{key}: field metadata differs from VARS: {bad[:3]}")
            feats, fs = self._read_layer(key)
            self._check_count(key, feats, self._count(key))
            feats_by_layer.append(feats)
            files += fs
            edited[key] = self._edit_date(key)
        tally: Counter = Counter()
        rows, names = merge_rows(feats_by_layer, code_field, vars_, tally, name_field)
        return {"cols": list(vars_), "rows": rows}, names, tally

    def process(self):
        files, edited = [], {}
        sa2, names, t2 = self._block(LAYERS_SA2, SA2_VARS, SA2_CODE, SA2_NAME, files, edited)
        sa1, _, t1 = self._block(LAYERS_SA1, SA1_VARS, SA1_CODE, None, files, edited)
        sa2["names"] = names
        tot2, tot1 = totals(sa2), totals(sa1)
        checks = {
            "curp_2023_sa2_sum": tot2["VAR_1_3"], "curp_2018_sa2_sum": tot2["VAR_1_2"],
            "curp_2023_sa1_sum": tot1["VAR_1_3"], "curp_2018_sa1_sum": tot1["VAR_1_2"],
            "curp_2023_published": NZ_CURP_2023, "curp_2018_published": NZ_CURP_2018,
        }
        for k in ("curp_2023_sa2_sum", "curp_2023_sa1_sum"):
            if abs(checks[k] / NZ_CURP_2023 - 1) > 0.005:
                raise RuntimeError(f"{k} = {checks[k]:,} is more than 0.5% off the published {NZ_CURP_2023:,}")
        for k in ("curp_2018_sa2_sum", "curp_2018_sa1_sum"):
            if abs(checks[k] / NZ_CURP_2018 - 1) > 0.005:
                raise RuntimeError(f"{k} = {checks[k]:,} is more than 0.5% off the published {NZ_CURP_2018:,}")
        if not 2300 <= len(sa2["rows"]) <= 2500:
            raise RuntimeError(f"expected about 2,395 SA2s, got {len(sa2['rows'])}")
        s2, s1 = suppressed(t2), suppressed(t1)
        print(f"    SA2: {len(sa2['rows'])} areas × {len(SA2_VARS)} fields, {s2['total']} null cells {s2['by_kind']}")
        print(f"    SA1: {len(sa1['rows'])} areas × {len(SA1_VARS)} fields, {s1['total']} null cells {s1['by_kind']}")
        print(f"    usually resident population 2023: Σ SA2 {checks['curp_2023_sa2_sum']:,}, Σ SA1 "
              f"{checks['curp_2023_sa1_sum']:,}, published {NZ_CURP_2023:,}")
        return {
            "vintage": "2023 Census, on 2023 SA2 and SA1 boundaries",
            "_files": files,
            "year": 2023,
            "growth_years": [2018, 2023],
            "edited": edited,
            "universes": UNIVERSES,
            "vars": VAR_INFO,
            "rounding": "Counts are fixed-randomly rounded to base 3 (FRR3) and suppressed under 6; medians and means "
                        "are noise-protected and suppressed under 6 units. Sums of areas are approximate (≈).",
            "sa2": sa2,
            "sa1": sa1,
            "suppressed": {"sa2": s2, "sa1": s1},
            "totals": {"sa2": tot2, "sa1": tot1},
            "checks": checks,
        }

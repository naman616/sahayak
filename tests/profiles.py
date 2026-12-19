"""20 fake citizens with hand-derived answers (today = 2026-12-18). expect = exact set of 'eligible' schemes.
Each case says why it is interesting. The expected sets were worked out from the official rules, not from the engine."""
BASE = dict(state="Maharashtra", dob="1990-01-01", gender="male", occupation="salaried_private", residence="urban",
            annual_family_income=500000, category="general", disability_percent=0, has_udid=False, owns_agri_land=False,
            land_hectares=0, income_tax_payer=False, govt_service_or_pension_in_family=False, registered_professional=False,
            covered_other_pension=False, studying_after_10th=False, among_first_two_children=False, receives_other_scholarship=False,
            marital_status="married", pregnant_or_lactating=False, has_girl_child_under_10=False, ssy_accounts_existing=0,
            ration_card_type="white", bpl=False, pmuy_listed_group=False, has_lpg_connection=True, has_bank_account=True,
            house_status="pucca", received_housing_assistance=False, wants_business_loan=False, wants_new_enterprise=False,
            secc_listed=False, age_related_impairment=False, has_vending_proof=False, receives_maternity_benefit_other=False,
            only_unmarried_woman_in_family=False, can_install_rooftop_solar=False, got_solar_subsidy=False,
            girl_born_after_apr_2023=False, traditional_trade=False, farm_water_no_power=False)
FARMER = dict(occupation="farmer", residence="rural", owns_agri_land=True, land_hectares=1.2, dob="1990-06-12")
WOMAN = dict(gender="female", dob="1990-03-03")
PREG = dict(WOMAN, dob="2000-04-04", occupation="homemaker", house_status="kutcha", annual_family_income=200000, ration_card_type="yellow",
            bpl=True, has_lpg_connection=False, pregnant_or_lactating=True, pregnancy_order=1, second_child_is_girl=False)

PROFILES = [
    ("01 base urban employee", {}, {"pmjjby", "pmsby", "apy", "mjpjay"}),
    ("02 pune farmer, kutcha house", dict(FARMER, house_status="kutcha", annual_family_income=90000, ration_card_type="orange"),
     {"pm-kisan", "pmfby", "kcc", "pm-kmy", "pmjjby", "pmsby", "pmay-g", "apy", "eshram", "mjpjay", "namo-shetkari", "gopinath-munde", "pmksy-pdmc"}),
    ("03 farmer, family pays income tax", dict(FARMER, income_tax_payer=True), {"pmfby", "kcc", "pmjjby", "pmsby", "mjpjay", "gopinath-munde", "pmksy-pdmc"}),
    ("04 farmer aged 41 (too old for pension)", dict(FARMER, dob="1985-06-12", land_hectares=1.5),
     {"pm-kisan", "pmfby", "kcc", "pmjjby", "pmsby", "eshram", "mjpjay", "namo-shetkari", "gopinath-munde", "pmksy-pdmc"}),
    ("05 BOUNDARY farmer exactly 40 today, exactly 2 ha", dict(FARMER, dob="1986-12-18", land_hectares=2.0),
     {"pm-kisan", "pmfby", "kcc", "pm-kmy", "pmjjby", "pmsby", "apy", "eshram", "mjpjay", "namo-shetkari", "gopinath-munde", "pmksy-pdmc"}),
    ("06 BOUNDARY pension: turns 60 tomorrow", dict(dob="1966-12-19", occupation="retired", bpl=True, annual_family_income=100000), {"pmsby", "mjpjay"}),
    ("07 BOUNDARY pension: turned 60 today", dict(dob="1966-12-18", occupation="retired", bpl=True, annual_family_income=100000), {"ignoaps", "pmsby", "mjpjay"}),
    ("08 BOUNDARY student income exactly 8 lakh", dict(dob="2004-05-05", occupation="student", studying_after_10th=True,
                                                    among_first_two_children=True, annual_family_income=800000), {"ebc-shahu", "pmjjby", "pmsby", "apy", "mjpjay"}),
    ("09 BOUNDARY student income 8 lakh + Re 1", dict(dob="2004-05-05", occupation="student", studying_after_10th=True,
                                                   among_first_two_children=True, annual_family_income=800001), {"pmjjby", "pmsby", "apy", "mjpjay"}),
    ("10 BOUNDARY Ladki Bahin income exactly 2.5 lakh", dict(WOMAN, annual_family_income=250000), {"ladki-bahin", "pmjjby", "pmsby", "apy", "mjpjay", "msrtc-women"}),
    ("11 BOUNDARY Ladki Bahin income 2.5 lakh + Re 1", dict(WOMAN, annual_family_income=250001), {"pmjjby", "pmsby", "apy", "mjpjay", "msrtc-women"}),
    ("12 BOUNDARY Ladki Bahin turned 21 today (unmarried, only one)", dict(gender="female", dob="2005-12-18", marital_status="unmarried",
                                                                         only_unmarried_woman_in_family=True, occupation="unemployed",
                                                                         annual_family_income=100000), {"ladki-bahin", "pmjjby", "pmsby", "apy", "mjpjay", "msrtc-women"}),
    ("13 BOUNDARY Ladki Bahin turns 21 tomorrow", dict(gender="female", dob="2005-12-19", marital_status="unmarried",
                                                      only_unmarried_woman_in_family=True, occupation="unemployed",
                                                      annual_family_income=100000), {"pmjjby", "pmsby", "apy", "mjpjay", "msrtc-women"}),
    ("14 BOUNDARY PM-JAY aged exactly 70", dict(dob="1956-12-18", occupation="retired", bpl=True, ration_card_type="yellow",
                                              annual_family_income=100000, age_related_impairment=True), {"pmjay", "ignoaps", "rvy", "pmsby", "mjpjay", "sbsy", "vayoshri", "msrtc-senior"}),
    ("15 BOUNDARY PM-JAY turns 70 tomorrow (not on list)", dict(dob="1956-12-19", occupation="retired", bpl=True, ration_card_type="yellow",
                                                             annual_family_income=100000, age_related_impairment=True), {"ignoaps", "rvy", "pmsby", "mjpjay", "sbsy", "vayoshri", "msrtc-senior"}),
    ("16 street vendor with proof", dict(occupation="street_vendor", dob="1991-01-01", has_vending_proof=True), {"pm-svanidhi", "pmjjby", "pmsby", "apy", "eshram", "mjpjay"}),
    ("17 street vendor without proof", dict(occupation="street_vendor", dob="1991-01-01", has_vending_proof=False), {"pmjjby", "pmsby", "apy", "eshram", "mjpjay"}),
    ("18 pregnant, first child, poor, urban kutcha", PREG, {"pmmvy", "ladki-bahin", "pmuy", "pmjjby", "pmsby", "pmay-u", "apy", "jsy", "mjpjay", "msrtc-women"}),
    ("19 pregnant, second child is a boy", dict(PREG, pregnancy_order=2, second_child_is_girl=False), {"ladki-bahin", "pmuy", "pmjjby", "pmsby", "pmay-u", "apy", "jsy", "mjpjay", "msrtc-women"}),
    ("20 third child + two Sukanya accounts already", dict(PREG, pregnancy_order=3, has_girl_child_under_10=True, ssy_accounts_existing=2),
     {"ladki-bahin", "pmuy", "pmjjby", "pmsby", "pmay-u", "apy", "jsy", "mjpjay", "msrtc-women"}),
]


def full(extra):
    return dict(BASE, **extra)

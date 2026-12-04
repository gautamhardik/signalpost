"""Regressions from the independent audit of 4 Dec 2026 (300 unseen companies, every published
website fetched again and its organisation numbers compared with the register).

Each identity test is a real case from that audit, reduced to the text that mattered.
"""
from __future__ import annotations

import json
from datetime import date

import pytest

from norway_company_agent import identity
from norway_company_agent.activity import ActivityRecord, is_publishable_news
from norway_company_agent.batch import load_profiles, read_organisation_inputs, terminal_envelope
from norway_company_agent.identity import assess_website_identity, organisation_numbers_in_text
from norway_company_agent.jobs import AUDIENCE_PAGE_TITLE
from norway_company_agent.research import generate_deterministic_company_summary, synthesize_company_intelligence


def _profile(name, url, *, org="912345678", title="", text="", registry=None, pages=None, locations=None, roles=None, requested=None):
    value = {"final_url": url, "title": title, "main_text_excerpt": text, "pages": pages or []}
    if requested:
        value["requested_url"] = requested
    return {
        "organisation_number": org,
        "name": name,
        "legal_form": "AS",
        "evidence": {
            "registry": {"value": registry or {}},
            "locations": {"value": {"locations": locations or []}},
            "roles": {"value": {"roles": roles or []}},
            "website": {"status": "available", "source_url": url, "value": value},
        },
    }


@pytest.fixture(autouse=True)
def _no_resolver():
    previous = identity.ORG_NAME_RESOLVER
    identity.ORG_NAME_RESOLVER = None
    yield
    identity.ORG_NAME_RESOLVER = previous


# --- care-of addresses ---------------------------------------------------------------------

def test_care_of_address_does_not_match_every_page():
    """RAGAS AS, "c/o Ragnar Slettestøl Kvenildveien 26C": the street used to be cut down to the
    letter "c", which is on every page, and ragas.io (an AI library) was published."""
    profile = _profile(
        "RAGAS AS", "https://www.ragas.io/", org="993356131", title="Ragas · Adopt AI as fast as it improves",
        text="Ragas is the open-source library that makes your application verifiable: define what good looks like, see where you fall short. " * 3,
        registry={"forretningsadresse.adresse": "c/o Ragnar Slettestøl Kvenildveien 26C", "forretningsadresse.postnummer": "7072", "forretningsadresse.poststed": "HEIMDAL"},
    )
    assessment = assess_website_identity(profile)
    assert not assessment["registry_identity"]["street_match"]
    assert not assessment["publishable"]


def test_care_of_address_still_matches_its_real_street():
    profile = _profile(
        "OSLO KJØLESERVICE AS", "https://oslokjoleservice.no/", title="Oslo Kjøleservice AS",
        text="Oslo Kjøleservice AS leverer kjølemaskiner og varmepumper. Besøk oss i Krokliveien 50, 0584 Oslo. " * 3,
        registry={"forretningsadresse.adresse": "c/o Sander Jensen Krokliveien 50", "forretningsadresse.postnummer": "0584", "forretningsadresse.poststed": "OSLO"},
    )
    found = assess_website_identity(profile)["registry_identity"]
    assert found["street_match"] and found["postcode_match"]


def test_house_number_letter_is_optional_but_the_number_is_not():
    """TS AFRO AS is registered at Markveien 32A; its site writes "Markveien 32"."""
    registry = {"forretningsadresse.adresse": "Markveien 32A", "forretningsadresse.postnummer": "0554", "forretningsadresse.poststed": "OSLO"}
    same = _profile("TS AFRO AS", "https://www.tsafro.com/", title="Ts afrostyle", text="Ts afrostyle, Markveien 32, Oslo Norway. " * 4, registry=registry)
    other = _profile("TS AFRO AS", "https://www.tsafro.com/", title="Ts afrostyle", text="Ts afrostyle, Markveien 320, Oslo Norway. " * 4, registry=registry)
    assert assess_website_identity(same)["registry_identity"]["street_match"]
    assert not assess_website_identity(other)["registry_identity"]["street_match"]


# --- postcode ------------------------------------------------------------------------------

def test_postcode_inside_other_digits_is_not_a_postcode():
    """KAE INVEST AS (0268 Oslo) was matched to kae-capital.com, an Indian venture fund, because
    "0268" occurred somewhere in the page's digits."""
    profile = _profile(
        "KAE INVEST AS", "https://kae-capital.com/", org="998407958", title="Home - Kae Capital",
        text="Kae Capital is investing in India's boldest founders. Call +91 22 4002 6800 or 1800 102 6812. Portfolio value $7.7B. Invest with us. " * 3,
        registry={"forretningsadresse.adresse": "Hafrsfjordgata 26B", "forretningsadresse.postnummer": "0268", "forretningsadresse.poststed": "OSLO"},
        locations=[{"name": "KAE INVEST AS", "address": {"postnummer": "0268", "poststed": "OSLO"}}],
    )
    assessment = assess_website_identity(profile)
    assert not assessment["registry_identity"]["postcode_match"]
    assert not assessment["publishable"]


def test_postcode_next_to_its_place_counts():
    profile = _profile(
        "KINGSPA AS", "https://kingspa.no/", title="Kingspa – Badestamper og utebadstuer",
        text="Kingspa leverer badestamper og utebadstuer. Kingspa AS, Støveien 278, 8430 Myre. " * 4,
        registry={"forretningsadresse.adresse": "Støveien 278", "forretningsadresse.postnummer": "8430", "forretningsadresse.poststed": "MYRE"},
    )
    assessment = assess_website_identity(profile)
    assert assessment["registry_identity"]["postcode_match"] and assessment["publishable"]


# --- a workplace that only repeats the company name -----------------------------------------

def test_subunit_with_the_company_name_is_not_corroboration():
    """HOUSE OF ELLIE AS (property rental, Kvaløya) was matched to houseofellie.com, a handbag
    brand: its only workplace has the same name, which was counted as proof."""
    profile = _profile(
        "HOUSE OF ELLIE AS", "https://www.houseofellie.com/", org="836514432", title="House of Ellie",
        text="House of Ellie. Every piece is an original House of Ellie design, handcrafted in Kenya by skilled women artisans. " * 3,
        registry={"forretningsadresse.adresse": "Ersfjordvegen 57", "forretningsadresse.postnummer": "9107", "forretningsadresse.poststed": "KVALØYA"},
        locations=[{"name": "HOUSE OF ELLIE AS", "address": {"adresse": ["Ersfjordvegen 57"], "postnummer": "9107", "poststed": "KVALØYA"}}],
    )
    assessment = assess_website_identity(profile)
    assert not assessment["registry_identity"]["strong_corroboration"]
    assert not assessment["publishable"]


# --- another legal entity's organisation number ------------------------------------------------

MURISOR_TEXT = "Murisør er totalentreprenør og eiendomsutvikler på Sørlandet. Mur i Sør Eiendom utvikler boliger. Sentrumsveien 37, 4640 Søgne. " * 3
MURISOR_REGISTRY = {"forretningsadresse.adresse": "Sentrumsveien 37", "forretningsadresse.postnummer": "4640", "forretningsadresse.poststed": "SØGNE"}


def _murisor(pages):
    return _profile("MUR I SØR EIENDOM AS", "https://murisor.no/", org="992277122", title="Murisør | Totalentreprenør og eiendomsutvikler",
                    text=MURISOR_TEXT, registry=MURISOR_REGISTRY, pages=pages)


def test_sister_company_number_on_a_contact_page_blocks_the_site():
    """MUR I SØR EIENDOM AS was matched to murisor.no, which prints MUR I SØR AS's number
    (986 760 830) on its contact page only."""
    pages = [{"url": "https://murisor.no/kontakt", "title": "Kontakt", "main_text_excerpt": "", "organisation_numbers": ["986760830"]}]
    assessment = assess_website_identity(_murisor(pages))
    assert not assessment["publishable"]
    assert assessment["other_organisation_numbers"] == ["986760830"]


def test_register_lookup_names_the_owner_of_the_site():
    identity.ORG_NAME_RESOLVER = {"986760830": "MUR I SØR AS"}.get
    pages = [{"url": "https://murisor.no/kontakt", "title": "Kontakt", "main_text_excerpt": "", "organisation_numbers": ["986760830"]}]
    assessment = assess_website_identity(_murisor(pages))
    assert not assessment["publishable"]
    assert assessment["site_owner"] == {"organisation_number": "986760830", "name": "MUR I SØR AS"}
    assert "MUR I SØR AS" in " ".join(assessment["reasons"])


def test_partner_number_on_a_site_titled_with_the_company_is_no_conflict():
    """ALARM SYSTEMER AS's own site mentions a partner's organisation number."""
    identity.ORG_NAME_RESOLVER = {"991469028": "TEAM SECURITY AS"}.get
    profile = _profile(
        "ALARM SYSTEMER AS", "https://1alarm.no/", org="928498883", title="Alarm Systemer AS - Din lokale sikkerhetsleverandør",
        text="Alarm Systemer AS leverer alarm og sikkerhet i Kragerø. Bråteveien 11, 3772 Kragerø. " * 3,
        registry={"hjemmeside": "www.1alarm.no", "epostadresse": "post@1alarm.no", "forretningsadresse.adresse": "Bråteveien 11",
                  "forretningsadresse.postnummer": "3772", "forretningsadresse.poststed": "KRAGERØ"},
        pages=[{"url": "https://1alarm.no/vakt", "title": "Vakt", "main_text_excerpt": "", "organisation_numbers": ["991469028"]}],
    )
    assert assess_website_identity(profile)["publishable"]


def test_registered_site_of_the_managing_company_lends_no_content():
    """AL NORDSKOGEN BORETTSLAG registers vbbl.no (website and e-mail), the site of Vansjø
    Boligbyggelag. The registered address stands as a register fact, labelled with its owner;
    nothing on the site is attributed to the housing cooperative."""
    identity.ORG_NAME_RESOLVER = {"995981378": "VANSJØ BOLIGBYGGELAG"}.get
    profile = _profile(
        "AL NORDSKOGEN BORETTSLAG", "https://www.vbbl.no/", org="948588579", title="VBBL",
        text="Vansjø Boligbyggelag forvalter boliger i Moss og omegn. Varnaveien 34, 1523 Moss. " * 3,
        registry={"hjemmeside": "www.vbbl.no", "epostadresse": "post@vbbl.no"},
        pages=[{"url": "https://www.vbbl.no/personvern", "title": "Personvern", "main_text_excerpt": "", "organisation_numbers": ["995981378"]}],
    )
    assessment = assess_website_identity(profile)
    assert assessment["publishable"] and not assessment["content_attributable"]
    assert assessment["site_owner"]["name"] == "VANSJØ BOLIGBYGGELAG"
    assert "VANSJØ BOLIGBYGGELAG" in " ".join(assessment["reasons"])


def test_site_with_another_entitys_number_and_only_one_register_link_is_ambiguous():
    identity.ORG_NAME_RESOLVER = {"995331063": "MEEN AS"}.get
    profile = _profile(
        "MEEN EIENDOM AS", "https://meen.as/", org="921581378", title="Lei ATV, henger, båt og verktøy i Telemark | Meen AS",
        text="Meen AS leier ut ATV, henger og båt. " * 6,
        registry={"hjemmeside": "meen.as"},
        pages=[{"url": "https://meen.as/kontakt", "title": "Kontakt", "main_text_excerpt": "", "organisation_numbers": ["995331063"]}],
    )
    assessment = assess_website_identity(profile)
    assert not assessment["publishable"] and assessment["score"] == 0.6   # the runner reports it as ambiguous
    assert assessment["site_owner"]["name"] == "MEEN AS"


def test_own_number_on_any_page_verifies_the_site():
    profile = _profile(
        "KINGSPA AS", "https://kingspa.no/", org="929458079", title="Kingspa", text="Badestamper og utebadstuer. " * 6,
        pages=[{"url": "https://kingspa.no/kjopsvilkar", "title": "Kjøpsvilkår", "main_text_excerpt": "", "organisation_numbers": ["929458079"]}],
    )
    assessment = assess_website_identity(profile)
    assert assessment["publishable"] and assessment["score"] == 1.0


def test_organisation_numbers_are_read_only_where_written_as_such():
    text = "Org.nr 986 760 830. Ring 915 12 345 eller 22 69 51 00. Foretaksregisteret: NO 995981378 MVA. Ordre 912345678."
    assert organisation_numbers_in_text(text) == {"986760830", "995981378"}


# --- family names, groups and placeholders ---------------------------------------------------

def test_family_name_site_without_the_distinguishing_word_is_not_published():
    profile = _profile(
        "NORDVIK EIENDOM AS", "https://nordvik.no/", title="Nordvik – bil og verksted",
        text="Nordvik selger og reparerer biler. Nordvik Eiendom eier lokalene. Storgata 5, 8006 Bodø. " * 3,
        registry={"forretningsadresse.adresse": "Storgata 5", "forretningsadresse.postnummer": "8006", "forretningsadresse.poststed": "BODØ"},
    )
    assessment = assess_website_identity(profile)
    assert not assessment["publishable"]
    assert "eiendom" in " ".join(assessment["reasons"])


def test_family_name_site_with_the_distinguishing_word_in_its_domain_is_kept():
    profile = _profile(
        "BGO EIENDOM AS", "https://www.bgoeiendom.no/", title="Home",
        text="BGO Eiendom utvikler boligprosjekter i Bergen. BGO Eiendom AS, Torget 11, 5014 Bergen. " * 3,
        registry={"epostadresse": "glenn@bgoeiendom.no", "forretningsadresse.adresse": "Torget 11", "forretningsadresse.postnummer": "5014", "forretningsadresse.poststed": "BERGEN"},
    )
    assert assess_website_identity(profile)["publishable"]


def test_group_site_guessed_for_a_local_company_is_not_published():
    """ELEKTRO BODØ AS was matched to elektro.no, the group's site, by guessing the short name."""
    profile = _profile(
        "ELEKTRO BODØ AS", "https://elektro.no/", org="986446125", title="Elektrogruppen – Fra Trondheim i sør til Andenes i Nord.",
        text="Her finner du oss: Argon Elektro AS, Elektro Bodø AS, Elektro Helgeland AS. Hovedkontor Energihuset, Jernbaneveien 85, 8006 Bodø. " * 3,
        registry={"forretningsadresse.adresse": "Jernbaneveien 85", "forretningsadresse.postnummer": "8006", "forretningsadresse.poststed": "BODØ", "forretningsadresse.kommune": "BODØ"},
    )
    assert not assess_website_identity(profile)["publishable"]


def test_hosting_placeholder_is_not_a_company_website():
    """ELDRIMNE AS: eldrimne.no showed a One.com "under construction" page."""
    profile = _profile(
        "ELDRIMNE AS", "https://eldrimne.no/", org="934859316", title="Hosted By One.com | Webhosting made simple",
        text="This website is under construction. Come back soon to see what it's like. Build your website. Find your own domain. powered by one.com eldrimne",
        registry={"forretningsadresse.adresse": "c/o Hans Fredrik Lindøen-Kjellnes Friggs veg 13", "forretningsadresse.postnummer": "5221", "forretningsadresse.poststed": "NESTTUN"},
    )
    assert not assess_website_identity(profile)["publishable"]


# --- news and jobs ----------------------------------------------------------------------------

def _news(title, url, description=None):
    return ActivityRecord("a", "912345678", "news", title, description, "2025-09-30", url, "2026-12-04T00:00:00Z", "0" * 64, {"verified": True}, None)


@pytest.mark.parametrize("title,url,description", [
    ("Tidligere nyheter", "https://www.rescandi.no/tidligere-nyheter", None),             # an archive page
    ("Pressemeldinger", "https://www.rescandi.no/pressemelding-2026", None),               # an index page
    ("Feeding your Soul", "https://www.linderudveienboligsameie.com/blog/soul-j7ywt", None),  # template demo post
    ("Summer Retreat 2019", "https://www.linderudveienboligsameie.com/blog/summer-retreat-7slg3", None),
    ("Takterrase nyoppusset", "https://vaarfrue.no/intranett-eksempel/", None),             # a page that calls itself an example
    ("Parkering dugnad for alle beboere", "https://vaarfrue.no/grilling-pa-takterassen/", "Lorem ipsum dolor sit amet"),
])
def test_index_pages_and_template_posts_are_not_news(title, url, description):
    assert not is_publishable_news(_news(title, url, description), date(2026, 12, 4))


def test_real_articles_still_pass_the_new_filters():
    today = date(2026, 12, 4)
    assert is_publishable_news(_news("Representantskapsmøte 2. desember 2026", "https://irev.no/representantskapsmote-2-desember-2026/"), today)
    assert is_publishable_news(_news("Nyheter fra byggeplassen i Bodø", "https://example.no/nyheter/nyheter-fra-byggeplassen"), today)
    assert is_publishable_news(_news("Vi tester ny borerigg i Nordsjøen", "https://example.no/nyheter/vi-tester-ny-borerigg"), today)


def test_careers_information_pages_are_not_job_ads():
    for title in ("Studenter og nyutdannede", "Åpen søknad", "Sommerjobb", "For students and graduates"):
        assert AUDIENCE_PAGE_TITLE.fullmatch(title.casefold()), title
    for title in ("Lærling elektriker", "Prosjektleder VVS", "Student assistant, finance"):
        assert not AUDIENCE_PAGE_TITLE.fullmatch(title.casefold()), title


# --- summary: missing is not zero, filed is not "not filed" --------------------------------------

def _holding_profile():
    return {
        "organisation_number": "912407101", "name": "LHF HOLDING AS", "legal_form": "AS", "municipality": "OSLO",
        "industry_label": "Byggeteknisk konsulentvirksomhet", "employees": None,
        "evidence": {
            "financials": {
                "status": "available", "source_url": "https://data.brreg.no/regnskapsregisteret/regnskap/912407101",
                "retrieved_at": "2026-12-04T06:54:21Z", "content_sha256": "a" * 64,
                "value": {"records": [{"year": 2025, "period": {"fraDato": "2025-01-01", "tilDato": "2025-12-31"}, "currency": "NOK",
                                       "revenue": None, "operating_result": -2477.0, "annual_result": 154002.0, "assets": 711395.0, "equity": 173805.0}]},
            },
        },
    }


def test_filed_accounts_without_revenue_are_not_called_unfiled():
    summary = generate_deterministic_company_summary(_holding_profile())
    assert "2025 annual accounts report no operating revenue" in summary
    assert "a net profit of NOK 154,002" in summary and "total assets of NOK 711,395" in summary
    assert "not filed" not in summary and "not been filed" not in summary and "No filed annual accounts" not in summary
    assert "the filed annual accounts report no revenue figure" in summary


def test_missing_employee_count_is_never_written_as_zero():
    synthesis = synthesize_company_intelligence(_holding_profile())
    scale = synthesis["conclusions"]["scale_assessment"]
    assert "0 employees" not in scale and "0 registered employees" not in scale
    assert "no employee count in the register" in scale
    assert "filed but report no revenue line" in scale
    assert synthesis["how_big_is_it"]["employees"] is None


def test_receipts_never_carry_an_invented_hash_or_date():
    synthesis = synthesize_company_intelligence(_holding_profile())
    for receipt in synthesis["claim_level_narrative_examples"]:
        assert receipt["retrieved_at"] == "2026-12-04T06:54:21Z"
        assert receipt["content_sha256"] == "a" * 64


def test_foreign_currency_accounts_are_not_labelled_nok():
    profile = _holding_profile()
    profile["evidence"]["financials"]["value"]["records"][0].update(currency="USD", revenue=67956000000.0)
    how_big = synthesize_company_intelligence(profile)["how_big_is_it"]
    assert how_big["revenue"] == 67956000000.0 and how_big["currency"] == "USD" and how_big["revenue_nok"] is None


# --- input: one bad row never costs the batch -----------------------------------------------------

def test_messy_input_gives_one_record_per_company(tmp_path):
    path = tmp_path / "batch.csv"
    path.write_text("organisation_number\n923609016\n12345\n923 609 016\nhello world\n927124238,TOMRA SYSTEMS ASA\n", encoding="utf-8")
    records = read_organisation_inputs(path)
    assert [r["organisation_number"] for r in records] == ["923609016", "invalid-input-3", "invalid-input-5", "927124238"]
    assert records[0]["duplicate_rows"] == 1
    assert records[1]["invalid_input"] == "12345"


def test_other_key_names_and_json_shapes_are_read(tmp_path):
    jsonl = tmp_path / "batch.jsonl"
    jsonl.write_text('{"orgnr":"923609016"}\n{"organisasjonsnummer":927124238}\n', encoding="utf-8")
    assert [r["organisation_number"] for r in read_organisation_inputs(jsonl)] == ["923609016", "927124238"]
    wrapped = tmp_path / "batch.json"
    wrapped.write_text(json.dumps({"companies": [{"organisation_number": "923609016"}, "927124238"]}), encoding="utf-8")
    assert [r["organisation_number"] for r in read_organisation_inputs(wrapped)] == ["923609016", "927124238"]


def test_row_without_a_number_gets_a_not_applicable_result():
    profiles, metadata = load_profiles(None, ["invalid-input-1"])
    assert metadata["invalid_inputs"] == 1
    envelope = terminal_envelope(profiles[0], run_id="r", modules=["registry"], started_at="s", completed_at="c")
    assert envelope["state"] == "not_applicable"
    assert envelope["modules"]["registry"]["state"] == "not_applicable"


def test_registry_fetch_retries_a_dropped_connection(monkeypatch):
    """A server closing the connection must be retried and reported, never raised (it failed a whole company)."""
    import http.client

    from norway_company_agent import http as http_module

    calls = []

    def dropped(request, timeout=0):
        calls.append(request.full_url)
        raise http.client.RemoteDisconnected("Remote end closed connection without response")

    monkeypatch.setattr(http_module.urllib.request, "urlopen", dropped)
    monkeypatch.setattr(http_module.time, "sleep", lambda seconds: None)
    result = http_module.fetch_json("https://data.brreg.no/enhetsregisteret/api/enheter/934924436", attempts=3)
    assert len(calls) == 3
    assert result.error == "RemoteDisconnected"
    assert result.status == 0


def test_recruiting_system_advert_and_staff_login_are_not_hiring_facts():
    """Seen on a never-seen sample: "Career site by Teamtailor" was published as a job opening and
    the employee log-in as the company's job board."""
    from norway_company_agent.jobs import JobRecord, is_publishable_job, job_board_url

    assert job_board_url("https://app.teamtailor.com/companies/FZmDd-XI-Kw@eu/dashboard") is None
    assert job_board_url("https://www.teamtailor.com/?utm_campaign=poweredby&utm_source=career-site") is None
    assert job_board_url("https://acme.teamtailor.com/jobs/123-developer") is not None
    fields = {name: None for name in JobRecord.__dataclass_fields__}
    fields.update(
        job_title="Career site by Teamtailor",
        source_url="https://www.teamtailor.com/?utm_campaign=poweredby&utm_content=careers.example.no",
        found_on_url="https://careers.example.no/",
        extraction_method="ats_link",
        posting_evidence=("ats_listing",),
    )
    assert not is_publishable_job(JobRecord(**fields))


def test_portal_ads_linked_from_an_article_are_not_the_site_owners_jobs():
    """Smoke test: a chamber of commerce article listing members' trainee jobs on finn.no was
    published as 13 job openings of the chamber itself."""
    from norway_company_agent.jobs import portal_link_is_own_vacancy

    article = "https://www.bergen-chamber.no/aktuelt/artikkel/flere-ledige-trainee-stillinger"
    assert not portal_link_is_own_vacancy(article, "https://www.finn.no/job/ad/482166627")
    assert not portal_link_is_own_vacancy("https://example.no/", "https://www.finn.no/job/ad/482166627")
    assert portal_link_is_own_vacancy("https://www.stadt.no/careers/", "https://arbeidsplassen.nav.no/stillinger/stilling/9d6fed29")
    assert portal_link_is_own_vacancy("https://example.no/om-oss/ledige-stillinger", "https://www.finn.no/job/ad/1")
    # An employer's own applicant-tracking board is not a shared portal.
    assert portal_link_is_own_vacancy(article, "https://acme.teamtailor.com/jobs/123-developer")


def test_site_showing_only_a_longer_named_relatives_number_belongs_to_that_relative():
    """Smoke test: WEGGERSEN AS (property letting) was given optiker.weggersen.no, whose only
    organisation number is Optiker Trond Weggersen AS at the same address."""
    identity.ORG_NAME_RESOLVER = {"947575112": "Optiker Trond Weggersen AS"}.get
    profile = _profile(
        "WEGGERSEN AS", "https://optiker.weggersen.no/", org="988925128", title="Interoptik Weggersen – Din Personlige Optiker",
        text="Interoptik Weggersen er din personlige optiker i Vikersund. Vikersundgata 31, 3370 Vikersund. Synsprøve og kontaktlinser. " * 3,
        registry={"forretningsadresse.adresse": "Vikersundgata 31", "forretningsadresse.postnummer": "3370", "forretningsadresse.poststed": "VIKERSUND"},
        pages=[{"url": "https://optiker.weggersen.no/", "title": "Interoptik Weggersen", "main_text_excerpt": "", "organisation_numbers": ["947575112"]}],
    )
    assessment = assess_website_identity(profile)
    assert not assessment["publishable"]
    assert assessment["site_owner"] == {"organisation_number": "947575112", "name": "Optiker Trond Weggersen AS"}

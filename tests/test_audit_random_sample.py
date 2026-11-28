"""Regressions from the audit of a fresh random 100-company sample (28 Nov 2026) and the
final Builderr review: a job-board link crashing a whole company, search-found social
profiles published on name alone, an owner's or group's site lending its content, website
builders' template posts published as news, and summary wording."""
from __future__ import annotations

from datetime import date

from norway_company_agent.activity import ActivityRecord, is_publishable_news
from norway_company_agent.adapters import extract_all_adapter_observations
from norway_company_agent.adapters.base import BaseSourceAdapter
from norway_company_agent.identity import assess_social_identity, assess_website_identity
from norway_company_agent.jobs import extract_jobs_from_crawl_material
from norway_company_agent.research import _short_description, generate_deterministic_company_summary


def _site_profile(name, url, *, title, text="", registry=None, municipality=None):
    return {
        "organisation_number": "912345678",
        "name": name,
        "municipality": municipality,
        "evidence": {
            "registry": {"value": registry or {}},
            "website": {
                "status": "available",
                "source_url": url,
                "value": {"final_url": url, "title": title, "main_text_excerpt": text, "pages": []},
            },
        },
    }


# --- a job-board link no longer crashes the company --------------------------------------

def test_job_board_link_on_a_verified_site_does_not_crash():
    profile = {"organisation_number": "971527056", "name": "ST SUNNIVA SKOLE", "evidence": {}}
    material = {"value": {"final_url": "https://stsunniva.no/", "pages": [{
        "url": "https://stsunniva.no/jobb", "html": "<html><body><h1>Jobb hos oss</h1></body></html>",
        "job_board_links": [{"url": "https://stsunniva.webcruiter.no/main/recruit/public/4571234", "text": "Lærer i matematikk", "kind": "link"}],
    }]}}
    jobs = extract_jobs_from_crawl_material(profile, material)  # raised TypeError before
    assert all(job.location is None for job in jobs)


def test_one_broken_adapter_keeps_the_other_sources():
    class Broken(BaseSourceAdapter):
        source_type = "broken"

        def extract_observations(self, profile):
            raise ValueError("boom")

    class Works(BaseSourceAdapter):
        source_type = "works"

        def extract_observations(self, profile):
            return [{"id": "ok-1"}]

    profile: dict = {}
    assert extract_all_adapter_observations(profile, [Broken(), Works()]) == [{"id": "ok-1"}]
    assert profile["adapter_errors"][0]["adapter"] == "Broken"


# --- search-found social profiles need more than the name --------------------------------

def _search_social(name, title, snippet, municipality="TRONDHEIM"):
    profile = {"organisation_number": "912345678", "name": name, "municipality": municipality, "evidence": {}}
    link = {"platform": "facebook", "url": "https://facebook.com/fjellheimsnekkeri", "title": title}
    return assess_social_identity(profile, link, is_search_discovery=True, context_snippet=snippet)


def test_search_found_profile_for_multi_word_name_needs_place_or_org_number():
    assert not _search_social("FJELLHEIM SNEKKERI AS", "Fjellheim Snekkeri | Facebook", "Vi bygger hus og hytter.")["publishable"]
    assert _search_social("FJELLHEIM SNEKKERI AS", "Fjellheim Snekkeri | Facebook", "Snekker i Trondheim siden 2004.")["publishable"]
    assert _search_social("FJELLHEIM SNEKKERI AS", "Fjellheim Snekkeri", "Org.nr 912 345 678")["publishable"]


def test_place_must_be_a_whole_word_in_the_search_result():
    # "Hå" is too short to count; "Moss" inside "Mossberg" is not the town.
    assert not _search_social("FJELLHEIM SNEKKERI AS", "Fjellheim Snekkeri", "Mossberg design", municipality="MOSS")["publishable"]


# --- an owner's or group's site does not lend its content --------------------------------

def test_owner_site_registered_by_a_property_company_lends_no_content():
    profile = _site_profile("ULLEVÅLSVEIEN 1 AS", "https://www.merkantilbygg.no/", title="Merkantilbygg AS",
                            text="Merkantilbygg eier og forvalter næringseiendom i Oslo, blant annet Ullevålsveien 1. " * 3,
                            registry={"hjemmeside": "www.merkantilbygg.no", "epostadresse": "post@merkantilbygg.no"})
    assessment = assess_website_identity(profile)
    assert assessment["publishable"] and not assessment["content_attributable"]


def test_registered_country_section_redirecting_to_group_pages_lends_no_content():
    profile = _site_profile("AXPO NORDIC AS", "https://www.axpo.com/group/en.html", title="Home | Axpo Group",
                            text="Axpo is Switzerland's largest producer of renewable energy. " * 3,
                            registry={"hjemmeside": "www.axpo.com/no", "epostadresse": "nordic@axpo.com"})
    assessment = assess_website_identity(profile)
    assert assessment["publishable"] and not assessment["content_attributable"]


def test_brand_site_that_names_the_company_keeps_its_content():
    profile = _site_profile("SANDEFJORD LUFTHAVN DRIFT AS", "https://www.torp.no/", title="Sandefjord lufthavn Torp",
                            text="Velkommen til Sandefjord lufthavn Torp. " * 4,
                            registry={"hjemmeside": "www.torp.no", "epostadresse": "post@torp.no", "forretningsadresse.kommune": "SANDEFJORD"})
    assert assess_website_identity(profile)["content_attributable"]


# --- website builders' template posts are not news ---------------------------------------

def _post(title):
    return ActivityRecord(
        activity_id="a", company_orgnr="912345678", activity_type="company_update", title=title, description=None,
        activity_date="2021-01-18", source_url="https://www.ventera.no/post/" + title.lower().replace(" ", "-"),
        retrieved_at="2026-11-28T00:00:00Z", content_sha256="0" * 64, identity_assessment={"verified": True},
        found_on_url="https://www.ventera.no/blogg",
    )


def test_wix_template_posts_are_not_news():
    today = date(2026, 11, 28)
    for title in ("Design en vakker blogg", "Bygg et helt bloggsamfunn", "Design a Stunning Blog", "Grow Your Blog Community"):
        assert not is_publishable_news(_post(title), today), title
    assert is_publishable_news(_post("Ny avtale om ventilasjonsrens i Sandnes"), today)


# --- summary wording ---------------------------------------------------------------------

def test_revenue_change_has_one_sign():
    profile = {
        "organisation_number": "928807886", "name": "YANI CONSTRUCT AS", "municipality": "LILLESTRØM",
        "industry_label": "Oppføring av bygninger", "legal_form": "AS",
        "evidence": {"financials": {"status": "available", "value": {"records": [
            {"revenue": 1714350, "currency": "NOK", "year": 2025, "account_type": "SELSKAP", "period": {"tilDato": "2025-12-31"}},
            {"revenue": 2400000, "currency": "NOK", "year": 2024, "account_type": "SELSKAP", "period": {"tilDato": "2024-12-31"}},
        ]}}},
    }
    summary = generate_deterministic_company_summary(profile)
    assert "-28" not in summary and "+" not in summary.split("revenue", 1)[1].split(")", 1)[0]


def test_short_description_ends_at_a_sentence_or_a_whole_word():
    text = ("Trysil Bryggeri ble startet i 2017, med målsetning om å tilby lokalbrygget kvalitetsøl til alle som bor i, "
            "besøker eller reiser innom Trysil og omegn. Vi brygger øl.")
    short = _short_description(text, 100)
    assert short.endswith("…") and not short.endswith(" …") and "Tr…" not in short
    assert _short_description("Vi lager møbler. Ring oss.", 100) == "Vi lager møbler"


# --- second pass on the same sample ------------------------------------------------------

def _job(url, title="Lærer/Lektor", method="html_link"):
    from norway_company_agent.jobs import JobRecord
    return JobRecord(
        job_id="j", company_orgnr="971527056", job_title=title, location=None, employment_type=None, department=None,
        description=None, published_at=None, deadline=None, source_url=url, retrieved_at="2026-11-28T00:00:00Z",
        content_sha256="0" * 64, identity_assessment={"verified": True}, extraction_method=method,
        posting_evidence=("ats_listing",), found_on_url="https://stsunniva.no/ledige-stillinger/",
    )


def test_job_site_search_and_filter_pages_are_not_job_ads():
    from norway_company_agent.jobs import is_publishable_job
    assert not is_publishable_job(_job("https://www.finn.no/job/search?location=1.20001.20061", "Oslo"))
    assert not is_publishable_job(_job("https://www.finn.no/job/search?occupation=1.64.176"))
    assert not is_publishable_job(_job("https://www.linkedin.com/in/shan-amin", "Shan Amin"))
    assert not is_publishable_job(_job("https://www.linkedin.com/company/kiamo/jobs/", "Linkedin", method="ats_link"))
    assert is_publishable_job(_job("https://www.finn.no/job/ad/476535251", "Kontaktlærer på småtrinnet ved St. Sunniva skole"))


def test_test_posts_are_not_news():
    assert not is_publishable_news(_post("Testing tesrting"), date(2026, 11, 28))
    assert is_publishable_news(_post("Testkjøring av nytt ventilasjonsanlegg i Sandnes"), date(2026, 11, 28))


# --- keyed search provider ---------------------------------------------------------------

def test_brave_search_results_become_candidates(monkeypatch):
    import io
    import json as _json
    from norway_company_agent import discovery

    sent = {}

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(req, timeout=0):
        sent["url"], sent["key"] = req.full_url, req.get_header("X-subscription-token")
        return _Resp(_json.dumps({"web": {"results": [
            {"url": "https://trysilbryggeri.no/", "title": "Trysil Bryggeri", "description": "Lokalt <strong>øl</strong> fra Trysil"},
        ]}}).encode())

    monkeypatch.setattr(discovery.urllib.request, "urlopen", fake_urlopen)
    results, raw = discovery.search_brave_api("TRYSIL BRYGGERI AS", "test-key")
    assert sent["key"] == "test-key" and "country=NO" in sent["url"]
    assert results[0]["url"] == "https://trysilbryggeri.no/" and results[0]["snippet"] == "Lokalt øl fra Trysil"
    assert raw
    assert discovery.search_brave_api("TRYSIL BRYGGERI AS", "") == ([], None)


# --- holdout sample (second random 100) --------------------------------------------------

def test_ats_login_and_careers_page_titles_are_not_job_ads():
    from norway_company_agent.jobs import is_publishable_job
    assert not is_publishable_job(_job("https://headenergy.recman.no/login.php", "Logg inn i RecMan", method="ats_link"))
    assert not is_publishable_job(_job("https://headenergy.recman.no/register.php", "Registrer deg", method="ats_link"))
    assert not is_publishable_job(_job("https://www.bonovo.no/karriere/jobb-og-karriere", "Jobb og karriere"))
    assert is_publishable_job(_job("https://acme.recman.no/job/12345", "Registeransvarlig økonomi", method="ats_link"))


def test_client_reference_pages_and_entities_in_titles():
    from norway_company_agent.activity import clean_activity_title
    today = date(2026, 11, 28)
    assert not is_publishable_news(_post("Elaris Elektrotavler AS"), today)
    assert not is_publishable_news(_post("Respirare Accounting Stavanger AS"), today)
    assert is_publishable_news(_post("Vi har inngått avtale med Elaris Elektrotavler AS"), today)
    assert clean_activity_title("Hvorfor vedlikehold er viktig selv med en posel&oslash;s st&oslash;vsuger") == \
        "Hvorfor vedlikehold er viktig selv med en poseløs støvsuger"

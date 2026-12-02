"""Parsers for the vendor documentation pages, run on saved copies of the pages."""
from pathlib import Path

import pytest

from agent_notes.registries.vendor_docs import (
    CLAUDE_MODELS_URL,
    CLAUDE_STATUS_URL,
    CODEX_MODELS_URL,
    OPENAI_PRICING_URL,
    SourceShapeError,
    parse_claude_models,
    parse_claude_status,
    parse_codex_slugs,
    parse_openai_prices,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "vendor_docs"


def _page(name: str) -> str:
    return (FIXTURES / name).read_text()


@pytest.fixture(scope="module")
def s1() -> str:
    return _page("s1_claude_models_overview.md")


@pytest.fixture(scope="module")
def s2() -> str:
    return _page("s2_claude_model_deprecations.md")


@pytest.fixture(scope="module")
def s3() -> str:
    return _page("s3_codex_models.md")


@pytest.fixture(scope="module")
def s4() -> str:
    return _page("s4_openai_pricing.md")


class TestClaudeModels:
    def test_available_rows_only(self, s1):
        rows, warnings = parse_claude_models(s1)
        assert [r["id"] for r in rows] == [
            "claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5",
            "claude-fable-5-1", "claude-fable-5", "claude-opus-5", "claude-opus-4-8",
            "claude-opus-4-7", "claude-opus-4-6", "claude-opus-4-5", "claude-sonnet-5",
            "claude-sonnet-4-6", "claude-haiku-4-5",
        ]
        assert warnings == []

    def test_limited_availability_and_retired_rows_are_excluded(self, s1):
        ids = {r["id"] for r in parse_claude_models(s1)[0]}
        assert not {i for i in ids if "mythos" in i}
        # Retired rows have no link: Opus 4.1, Opus 4, Sonnet 4.5, Sonnet 4.
        assert not ids & {"claude-opus-4-1", "claude-opus-4", "claude-sonnet-4-5", "claude-sonnet-4"}

    def test_row_fields(self, s1):
        by_id = {r["id"]: r for r in parse_claude_models(s1)[0]}
        assert by_id["claude-fable-5-2"] == {
            "id": "claude-fable-5-2", "display_name": "Claude Fable 5.2",
            "price_in": 8.0, "price_out": 40.0, "context_length": 1_000_000,
        }
        assert by_id["claude-opus-4-5"]["context_length"] == 200_000

    def test_from_price_gives_the_base_rate(self, s1):
        haiku = {r["id"]: r for r in parse_claude_models(s1)[0]}["claude-haiku-5-5"]
        assert (haiku["price_in"], haiku["price_out"]) == (0.10, 0.50)

    def test_unparsable_cell_is_null_with_warning(self, s1):
        page = s1.replace("| 1M tokens | 128K tokens | $8 / MTok | $40 / MTok |",
                          "| 1M tokens | 128K tokens | soon | $40 / MTok |", 1)
        rows, warnings = parse_claude_models(page)
        assert {r["id"]: r for r in rows}["claude-fable-5-2"]["price_in"] is None
        assert warnings == ["claude-fable-5-2: price_in not parsable from the vendor page"]

    def test_missing_heading_names_url_and_anchor(self, s1):
        with pytest.raises(SourceShapeError) as exc:
            parse_claude_models(s1.replace("## All models", "## Every model"))
        assert exc.value.url == CLAUDE_MODELS_URL
        assert "## All models" in exc.value.anchor
        assert CLAUDE_MODELS_URL in str(exc.value)

    def test_missing_table_header_names_the_header(self, s1):
        page = s1.replace("Base tokens: Input", "Input price")
        with pytest.raises(SourceShapeError) as exc:
            parse_claude_models(page)
        assert "Base tokens: Input" in exc.value.anchor

    def test_zero_rows_raises(self, s1):
        head = s1.split("## All models")[0]
        page = head + "## All models\n\n| Model | Capabilities: Context window | Capabilities: Max output " \
            "| Base tokens: Input | Base tokens: Output |\n| :---- | :---- | :---- | :---- | :---- |\n"
        with pytest.raises(SourceShapeError) as exc:
            parse_claude_models(page)
        assert "zero rows" in exc.value.anchor


class TestClaudeStatus:
    def test_states_with_date_suffix_stripped(self, s2):
        states, warnings = parse_claude_status(s2)
        assert states["claude-opus-4-5"] == "Deprecated"
        assert states["claude-haiku-4-5"] == "Active"
        assert states["claude-sonnet-4-5"] == "Retired"
        assert states["claude-fable-5-2"] == "Active"
        assert warnings == []

    def test_every_available_claude_model_has_a_state(self, s1, s2):
        states, _ = parse_claude_status(s2)
        assert {r["id"] for r in parse_claude_models(s1)[0]} <= set(states)

    def test_unknown_state_warns_and_is_skipped(self, s2):
        page = s2.replace("| claude-fable-5-2 | Active |", "| claude-fable-5-2 | Paused |", 1)
        states, warnings = parse_claude_status(page)
        assert "claude-fable-5-2" not in states
        assert len(warnings) == 1 and "claude-fable-5-2" in warnings[0]

    def test_missing_heading(self, s2):
        with pytest.raises(SourceShapeError) as exc:
            parse_claude_status(s2.replace("## Model status", "## Status"))
        assert exc.value.url == CLAUDE_STATUS_URL
        assert "## Model status" in exc.value.anchor

    def test_missing_header(self, s2):
        with pytest.raises(SourceShapeError) as exc:
            parse_claude_status(s2.replace("| API model name |", "| Model |", 1))
        assert "API model name" in exc.value.anchor


class TestCodexSlugs:
    def test_recommended_slugs_in_page_order(self, s3):
        slugs, warnings = parse_codex_slugs(s3)
        assert slugs == [
            "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-luna",
        ]
        assert warnings == []

    def test_slugs_outside_the_section_are_not_read(self, s3):
        page = s3.replace("## Other models", '## Other models\n\nslug="gpt-9-nope"', 1)
        assert "gpt-9-nope" not in parse_codex_slugs(page)[0]

    def test_extra_synthetic_slug_is_picked_up(self, s3):
        block = '<ModelDetails\n  slug="gpt-7-astra"\n/>\n\n'
        page = s3.replace("## Choosing a model", block + "## Choosing a model", 1)
        slugs, _ = parse_codex_slugs(page)
        assert slugs[-1] == "gpt-7-astra"

    def test_invalid_slug_is_dropped_with_warning(self, s3):
        page = s3.replace('slug="gpt-6-luna"', 'slug="gpt-6 luna/x"', 1)
        slugs, warnings = parse_codex_slugs(page)
        assert "gpt-6-luna" not in slugs and len(slugs) == 5
        assert len(warnings) == 1 and "gpt-6 luna/x" in warnings[0]

    def test_missing_heading(self, s3):
        with pytest.raises(SourceShapeError) as exc:
            parse_codex_slugs(s3.replace("## Recommended models", "## Our picks"))
        assert exc.value.url == CODEX_MODELS_URL
        assert "## Recommended models" in exc.value.anchor

    def test_zero_slugs_raises(self, s3):
        with pytest.raises(SourceShapeError) as exc:
            parse_codex_slugs(s3.replace('slug="', 'name="'))
        assert "zero rows" in exc.value.anchor


class TestOpenAIPrices:
    def test_standard_table_short_context(self, s4):
        prices, _ = parse_openai_prices(s4)
        assert prices["gpt-6.2-astra"] == {"price_in": 8.0, "price_out": 40.0}
        assert prices["gpt-6-luna"] == {"price_in": 0.10, "price_out": 0.50}
        assert prices["gpt-6.1-terra"] == {"price_in": 1.0, "price_out": 5.0}

    def test_every_codex_slug_has_a_price_row(self, s3, s4):
        prices, _ = parse_openai_prices(s4)
        assert set(parse_codex_slugs(s3)[0]) <= set(prices)

    def test_only_the_standard_table_is_read(self, s4):
        # The Batch, Flex and Fast tables list the same models at other rates.
        assert "| gpt-6.2-astra | $4.00 | $20.00 |" in s4
        assert parse_openai_prices(s4)[0]["gpt-6.2-astra"]["price_in"] == 8.0
        assert len(parse_openai_prices(s4)[0]) == 14

    def test_unparsable_price_is_none(self, s4):
        page = s4.replace("| gpt-6-luna | $0.10 |", "| gpt-6-luna | tbd |", 1)
        assert parse_openai_prices(page)[0]["gpt-6-luna"]["price_in"] is None

    def test_missing_heading(self, s4):
        with pytest.raises(SourceShapeError) as exc:
            parse_openai_prices(s4.replace("### Standard pricing data", "### Standard rates"))
        assert exc.value.url == OPENAI_PRICING_URL
        assert "### Standard pricing data" in exc.value.anchor

    def test_missing_header(self, s4):
        with pytest.raises(SourceShapeError) as exc:
            parse_openai_prices(s4.replace("Short context input", "Input", 1))
        assert "Short context input" in exc.value.anchor

    def test_zero_rows_raises(self):
        page = ("### Standard pricing data\n\n| Model | Short context input | Short context output "
                "| Short context cached input |\n| --- | --- | --- | --- |\n")
        with pytest.raises(SourceShapeError) as exc:
            parse_openai_prices(page)
        assert "zero rows" in exc.value.anchor


# --- F1a: a price-format change fails the parse ---------------------------

class TestPriceFormatChange:
    def test_claude_table_with_no_parsable_input_price_raises(self, s1):
        page = s1.replace(" / MTok | ", " per million | ")  # input column only
        with pytest.raises(SourceShapeError) as exc:
            parse_claude_models(page)
        assert exc.value.url == CLAUDE_MODELS_URL
        assert "Base tokens: Input" in exc.value.anchor

    def test_claude_table_with_no_parsable_output_price_raises(self, s1):
        page = s1.replace(" / MTok |\n", " per million |\n")
        with pytest.raises(SourceShapeError) as exc:
            parse_claude_models(page)
        assert "Base tokens: Output" in exc.value.anchor

    def test_one_unparsable_row_only_warns(self, s1):
        page = s1.replace("| $8 / MTok | $40 / MTok |", "| soon | $40 / MTok |", 1)
        rows, warnings = parse_claude_models(page)
        assert len(rows) == 14 and any("price_in" in w for w in warnings)

    def test_openai_table_with_no_parsable_price_raises(self, s4):
        section = s4.split("### Batch pricing data")[0]
        broken = section.replace("$", "USD ")
        page = broken + "### Batch pricing data" + s4.split("### Batch pricing data")[1]
        with pytest.raises(SourceShapeError) as exc:
            parse_openai_prices(page)
        assert exc.value.url == OPENAI_PRICING_URL
        assert "Short context input" in exc.value.anchor


# --- F4: implausible prices become null ------------------------------------

class TestPriceSanity:
    @pytest.mark.parametrize("cell", ["$0 / MTok", "$0.00 / MTok", "$5000 / MTok"])
    def test_claude_price_out_of_range_is_null_with_warning(self, s1, cell):
        page = s1.replace("| $8 / MTok | $40 / MTok |", f"| {cell} | $40 / MTok |", 1)
        rows, warnings = parse_claude_models(page)
        assert {r["id"]: r for r in rows}["claude-fable-5-2"]["price_in"] is None
        assert any("claude-fable-5-2 price_in" in w and "outside" in w for w in warnings)

    @pytest.mark.parametrize("cell", ["$0.00", "$1000.01"])
    def test_openai_price_out_of_range_is_null_with_warning(self, s4, cell):
        page = s4.replace("| gpt-6.2-astra | $8.00 |", f"| gpt-6.2-astra | {cell} |", 1)
        prices, warnings = parse_openai_prices(page)
        assert prices["gpt-6.2-astra"]["price_in"] is None
        assert any("gpt-6.2-astra price_in" in w for w in warnings)

    def test_the_cap_itself_is_allowed(self, s4):
        page = s4.replace("| gpt-6.2-astra | $8.00 |", "| gpt-6.2-astra | $1000.00 |", 1)
        assert parse_openai_prices(page)[0]["gpt-6.2-astra"]["price_in"] == 1000.0


# --- F6: id hygiene ---------------------------------------------------------

class TestIdHygiene:
    @pytest.mark.parametrize("slug", ["GPT-9-astra", "gpt-9..astra", "-gpt-9", "gpt-9-astra-20260101",
                                      "gpt-9-astra-2026-01-01", "kimi-9", "o3-pro"])
    def test_bad_codex_slugs_are_dropped_with_warning(self, s3, slug):
        page = s3.replace('slug="gpt-6-luna"', f'slug="{slug}"', 1)
        slugs, warnings = parse_codex_slugs(page)
        assert slug not in slugs
        assert any(slug in w for w in warnings)

    def test_dated_claude_slug_is_dropped_with_warning(self, s1):
        page = s1.replace("/models/opus-5-5/overview", "/models/opus-5-5-20260101/overview",)
        rows, warnings = parse_claude_models(page)
        assert "claude-opus-5-5-20260101" not in {r["id"] for r in rows}
        assert any("claude-opus-5-5-20260101" in w and "date" in w for w in warnings)

    def test_uppercase_claude_slug_is_dropped(self, s1):
        page = s1.replace("/models/opus-5-5/overview", "/models/Opus-5-5/overview",)
        rows, warnings = parse_claude_models(page)
        assert "claude-Opus-5-5" not in {r["id"] for r in rows}
        assert any("claude-Opus-5-5" in w for w in warnings)

    def test_display_name_is_capped(self, s1):
        page = s1.replace("[Claude Fable 5.2]", "[" + "x" * 300 + "]",)
        rows, _ = parse_claude_models(page)
        assert len({len(r["display_name"]) for r in rows if r["id"] == "claude-fable-5-2"}) == 1
        assert {r["id"]: r for r in rows}["claude-fable-5-2"]["display_name"] == "x" * 80


# --- F7: skipped rows are reported -----------------------------------------

class TestSkippedRowsWarn:
    def test_a_claude_row_with_no_link_and_no_reason_warns(self, s1):
        page = s1.replace("| [Claude Haiku 4.5](https://platform.claude.com/docs/en/models/haiku-4-5/overview) |",
                          "| Claude Haiku 4.5 |", 1)
        rows, warnings = parse_claude_models(page)
        assert "claude-haiku-4-5" not in {r["id"] for r in rows}
        assert any("Claude Haiku 4.5" in w for w in warnings)

    def test_documented_exclusions_stay_silent(self, s1):
        _, warnings = parse_claude_models(s1)
        assert warnings == []

    def test_a_status_row_with_no_name_warns(self, s2):
        page = s2.replace("| claude-fable-5-2 | Active |", "|  | Active |", 1)
        states, warnings = parse_claude_status(page)
        assert len(warnings) == 1 and "no model name" in warnings[0]

    def test_a_price_row_with_no_name_warns(self, s4):
        page = s4.replace("| gpt-6-luna | $0.10 |", "|  | $0.10 |", 1)
        prices, warnings = parse_openai_prices(page)
        assert "" not in prices and any("no model name" in w for w in warnings)

    def test_clean_pages_produce_no_warnings(self, s2, s4):
        assert parse_claude_status(s2)[1] == []
        assert parse_openai_prices(s4)[1] == []

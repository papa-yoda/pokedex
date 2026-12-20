import os
import re
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect


@pytest.fixture
def browser_context_args(browser_context_args, request):
    params = request.node.callspec.params
    return {**browser_context_args, "has_touch": params.get("size") == "mobile"}


def selected(page):
    return page.locator('#lcd [data-selected="true"]')


def active_tab(page):
    return page.locator('#lcd .tabs [data-active="true"]')


def press(page, key, count=1):
    for _ in range(count):
        page.keyboard.press(key)


# QWERTY picker rows: QWERTYUIOP / ASDFGHJKL / ZXCVBNM / _ - ' Del Done.
# The cursor starts on A (row 1, column 0).
def pick_done(page, downs=2, rights=4):
    press(page, "ArrowDown", downs)
    press(page, "ArrowRight", rights)
    expect(selected(page)).to_have_text("Done")
    press(page, "Enter")


def open_search(page):
    # Wait for the hero: the profile fetch resolves after the initial render.
    expect(page.locator("#screen-title")).to_contain_text("HI,")
    press(page, "Enter")  # Hero → Menu
    expect(selected(page)).to_have_text("Search Pokémon")
    press(page, "Enter")  # Menu → picker
    expect(page.locator("#screen-title")).to_have_text("Search Pokémon")


def search_pikachu(page):
    open_search(page)
    press(page, "ArrowUp")  # A → Q row
    press(page, "ArrowRight", 9)  # Q → P
    expect(selected(page)).to_have_text("P")
    press(page, "Enter")
    press(page, "ArrowDown", 3)  # P → L → M → Done (ragged rows clamp)
    expect(selected(page)).to_have_text("Done")
    press(page, "Enter")
    expect(selected(page)).to_have_text("Pikachu")


def seed_profile(live_url):
    with httpx.Client(trust_env=False, timeout=2) as client:
        client.put(
            f"{live_url}/api/v1/profile", json={"nickname": "Ace", "favorite_id": 25}
        ).raise_for_status()


def wait_portrait(page):
    """Wait until the hero GIF has actually loaded and is on screen."""
    portrait = page.locator("#lcd img.portrait")
    expect(portrait).to_be_visible()
    page.wait_for_function(
        "img => img.complete && img.naturalWidth > 0",
        arg=portrait.element_handle(),
    )
    return portrait


def wait_sprites(page, count):
    """Every result sprite on screen must really load, not just render."""
    sprites = page.locator("#lcd .rows img.result-sprite")
    expect(sprites).to_have_count(count)
    for handle in sprites.element_handles():
        page.wait_for_function(
            "img => img.complete && img.naturalWidth > 0", arg=handle
        )
    return sprites


def test_hero_layout_reserves_footer(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    portrait = wait_portrait(page)
    lcd = page.locator("#lcd")
    footer = page.locator("#screen-footer")
    expect(footer).to_have_text("A Menu")

    # The LCD must not scroll or spill.
    assert lcd.evaluate(
        "el => el.scrollHeight <= el.clientHeight && el.scrollWidth <= el.clientWidth"
    )

    lcd_box = lcd.bounding_box()
    body_box = page.locator("#screen-body").bounding_box()
    footer_box = footer.bounding_box()
    assert lcd_box and body_box and footer_box

    # The portrait is the dominant hero: it loads and fills most of the body.
    assert portrait.evaluate("img => img.naturalWidth > 0")
    portrait_box = portrait.bounding_box()
    assert portrait_box
    assert portrait_box["height"] >= body_box["height"] * 0.5

    # The trainer nickname lives in the top bar only: no hero-trainer line.
    expect(page.locator("#lcd .hero-trainer")).to_have_count(0)
    expect(lcd).not_to_contain_text("TRAINER")

    # No content row may intersect the reserved footer row.
    rows = {
        "portrait": portrait_box,
        "hero-name": page.locator("#lcd .hero-name").bounding_box(),
        "type-chips": page.locator("#lcd .hero .type-chips").bounding_box(),
        "stat-strip": page.locator("#lcd .stat-strip").bounding_box(),
    }
    for label, box in rows.items():
        assert box, label
        assert box["y"] + box["height"] <= footer_box["y"] + 0.5, (
            f"{label} overlaps the footer"
        )
        assert lcd_box["x"] <= box["x"], label
        assert box["x"] + box["width"] <= lcd_box["x"] + lcd_box["width"], label


def test_onboard_by_buttons(page, live_url):
    response = page.goto(live_url)
    assert response is not None and response.status == 200
    title = page.locator("#screen-title")
    expect(title).to_have_text("Your name")
    expect(selected(page)).to_have_text("A")
    pick_done(page)
    expect(page.get_by_role("status")).to_have_text("Pick a name")
    expect(title).to_have_text("Your name")
    page.reload()
    expect(selected(page)).to_have_text("A")
    page.keyboard.press("Enter")
    pick_done(page)
    expect(title).to_have_text("Favorite Pokémon")
    expect(selected(page)).to_have_text("Bulbasaur")
    # The favorite list is the full dex: Pikachu is index 9 of 12.
    press(page, "ArrowDown", 9)
    expect(selected(page)).to_have_text("Pikachu")
    page.keyboard.press("Enter")
    expect(title).to_have_text("HI, A")
    page.reload()
    expect(title).to_have_text("HI, A")
    expect(page.locator("#lcd")).to_contain_text(re.compile("Pikachu", re.IGNORECASE))
    expect(page.locator("#lcd")).to_contain_text(re.compile("Electric", re.IGNORECASE))


def test_qwerty_picker_navigation(page, live_url):
    page.goto(live_url)
    expect(selected(page)).to_have_text("A")
    press(page, "ArrowUp")
    expect(selected(page)).to_have_text("Q")  # A sits under Q
    press(page, "ArrowRight", 9)
    expect(selected(page)).to_have_text("P")
    press(page, "ArrowRight")  # Clamped at the end of the row
    expect(selected(page)).to_have_text("P")
    press(page, "ArrowDown", 3)
    expect(selected(page)).to_have_text("Done")  # Column clamps on shorter rows
    press(page, "ArrowLeft", 2)
    expect(selected(page)).to_have_text("'")
    press(page, "ArrowDown")  # Already on the last row
    expect(selected(page)).to_have_text("'")


def test_hero_and_menu(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    title = page.locator("#screen-title")
    expect(title).to_have_text("HI, ACE")
    portrait = page.locator("#lcd img.portrait")
    expect(portrait).to_have_attribute("src", "/api/v1/sprite/25.gif")
    expect(portrait).to_have_attribute("alt", "Animated portrait of Pikachu")
    lcd = page.locator("#lcd")
    expect(lcd).to_contain_text(re.compile("Pikachu", re.IGNORECASE))
    expect(lcd).to_contain_text(re.compile("Electric", re.IGNORECASE))
    press(page, "Enter")
    expect(title).to_have_text("Menu")
    expect(selected(page)).to_have_text("Search Pokémon")
    press(page, "ArrowDown")
    expect(selected(page)).to_have_text("Card catalog")
    press(page, "Enter")
    expect(page.get_by_role("status")).to_have_text("Available in Phase 2")
    expect(title).to_have_text("Menu")
    press(page, "Escape")
    expect(title).to_have_text("HI, ACE")


def test_detail_tabs(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    search_pikachu(page)
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Pikachu")
    lcd = page.locator("#lcd")
    expect(active_tab(page)).to_have_text("Overview")
    expect(lcd).to_contain_text("No. 025")
    expect(lcd).to_contain_text("0.4 m")
    expect(lcd).to_contain_text("6 kg")
    press(page, "ArrowRight")
    expect(active_tab(page)).to_have_text("Stats")
    expect(lcd).to_contain_text("HP")
    expect(lcd).to_contain_text("SPEED")
    expect(lcd).to_contain_text("Ground ×2")
    press(page, "ArrowRight")
    expect(active_tab(page)).to_have_text("Evolution")
    expect(lcd).to_contain_text("Raichu")
    press(page, "ArrowRight")  # Clamped on the last tab
    expect(active_tab(page)).to_have_text("Evolution")
    press(page, "ArrowLeft", 2)
    expect(active_tab(page)).to_have_text("Overview")


def test_detail_overview_sprite(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    search_pikachu(page)
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Pikachu")
    expect(active_tab(page)).to_have_text("Overview")
    sprite = page.locator("#lcd .overview-sprite img.detail-sprite")
    expect(sprite).to_have_attribute("src", "/api/v1/sprite/25.gif")
    expect(sprite).to_have_attribute("alt", "Animated portrait of Pikachu")
    page.wait_for_function(
        "img => img.complete && img.naturalWidth > 0", arg=sprite.element_handle()
    )

    # Reduced motion swaps the Overview sprite for its still first frame.
    page.emulate_media(reduced_motion="reduce")
    still = page.locator("#lcd .overview-sprite img.detail-sprite")
    expect(still).to_have_attribute("src", "/api/v1/sprite/25.png")
    expect(still).to_have_attribute("alt", "Portrait of Pikachu")
    page.wait_for_function(
        "img => img.complete && img.naturalWidth > 0", arg=still.element_handle()
    )


def test_detail_stats_tab(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    search_pikachu(page)
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Pikachu")
    press(page, "ArrowRight")
    expect(active_tab(page)).to_have_text("Stats")
    lcd = page.locator("#lcd")
    lcd_box = lcd.bounding_box()
    assert lcd_box

    # Pikachu's exact stats from the fixture, in display order.
    expected = [
        ("HP", 35),
        ("ATTACK", 55),
        ("DEFENSE", 40),
        ("SP.ATK", 50),
        ("SP.DEF", 50),
        ("SPEED", 90),
    ]
    rows = lcd.locator(".stat-rows .stat-row")
    expect(rows).to_have_count(6)
    widths = []
    for index, (label, value) in enumerate(expected):
        row = rows.nth(index)
        expect(row.locator(".stat-label")).to_have_text(label)
        expect(row.locator(".stat-value")).to_have_text(str(value))
        # Labels and values must really render: inside the LCD, not pushed
        # off the grid by the hero strip's named-area rules.
        for part in (row.locator(".stat-label"), row.locator(".stat-value")):
            box = part.bounding_box()
            assert box and box["width"] > 0 and box["height"] > 0, label
            assert lcd_box["x"] <= box["x"], label
            assert box["x"] + box["width"] <= lcd_box["x"] + lcd_box["width"] + 0.5, (
                label
            )
        # Fill width is clamp(value/255, 0, 1) of the track.
        fill = row.locator(".stat-fill")
        width = fill.evaluate("el => parseFloat(el.style.inlineSize)")
        assert abs(width - value / 255 * 100) < 0.01, label
        widths.append(width)
    assert widths[0] < widths[-1]  # HP 35 fills less than SPEED 90

    expect(lcd.locator(".weak-heading")).to_have_text("WEAK TO")
    expect(lcd.locator(".weak-list")).to_contain_text("Ground ×2")


def test_detail_load_failure_and_retry(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    search_pikachu(page)
    lcd = page.locator("#lcd")
    title = page.locator("#screen-title")

    def sever(route):
        route.abort()

    page.context.route("**/api/v1/pokemon/25", sever)
    press(page, "Enter")
    expect(lcd).to_contain_text("Could not load. A Retry")
    expect(page.locator("#screen-footer")).to_have_text("A Retry  B Back")

    # B backs to the parent results screen with the cursor intact.
    press(page, "Escape")
    expect(title).to_have_text("Catalog results")
    expect(selected(page)).to_have_text("Pikachu")

    # Reopening while offline fails again; once the API is back, A on the
    # error placeholder retries the fetch in place and succeeds.
    press(page, "Enter")
    expect(lcd).to_contain_text("Could not load. A Retry")
    page.context.unroute("**/api/v1/pokemon/25", sever)
    press(page, "Enter")
    expect(title).to_have_text("Pikachu")
    expect(active_tab(page)).to_have_text("Overview")
    expect(lcd).to_contain_text("No. 025")


def test_evolution_only_species_reachable(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    search_pikachu(page)
    press(page, "Enter")
    title = page.locator("#screen-title")
    expect(title).to_have_text("Pikachu")
    press(page, "ArrowRight")
    expect(active_tab(page)).to_have_text("Stats")
    press(page, "ArrowRight")
    expect(active_tab(page)).to_have_text("Evolution")
    lcd = page.locator("#lcd")
    # The flattened family is a list with a FAMILY heading; every row shows a
    # Showdown sprite and the name, like the search list. No fake ancestry
    # arrows and no HERE marker.
    expect(lcd).to_contain_text("FAMILY")
    expect(lcd).not_to_contain_text("→")
    expect(lcd).not_to_contain_text("HERE")
    sprites = wait_sprites(page, 3)
    assert [sprites.nth(i).get_attribute("src") for i in range(3)] == [
        "/api/v1/sprite/172.gif",
        "/api/v1/sprite/25.gif",
        "/api/v1/sprite/26.gif",
    ]
    expect(selected(page)).to_have_text("Pikachu")  # Cursor starts on self
    press(page, "ArrowDown")
    expect(selected(page)).to_have_text("Raichu")
    press(page, "Enter")
    expect(title).to_have_text("Raichu")
    expect(page.locator("#lcd")).to_contain_text("No. 026")
    press(page, "Escape")  # B restores the parent cursor
    expect(title).to_have_text("Pikachu")
    expect(active_tab(page)).to_have_text("Evolution")
    expect(selected(page)).to_have_text("Raichu")

    # A on the current member is a no-op: no duplicate screen is pushed.
    press(page, "ArrowUp")
    expect(selected(page)).to_have_text("Pikachu")
    press(page, "Enter")
    expect(title).to_have_text("Pikachu")
    press(page, "Escape")
    expect(title).to_have_text("Catalog results")


@pytest.mark.parametrize("activation", ["Enter", "Space"])
@pytest.mark.parametrize(
    ("tabs", "name", "cursor", "nickname"),
    [
        (1, "Up", "R", ""),
        (2, "Left", "D", ""),
        (3, "Right", "G", ""),
        (4, "Down", "V", ""),
        (6, "A — Select", "F", "F"),
    ],
)
def test_focused_picker_control_activates_once(
    page, live_url, activation, tabs, name, cursor, nickname
):
    page.goto(live_url)
    expect(selected(page)).to_have_text("A")
    press(page, "Tab", tabs)
    control = page.get_by_role("button", name=name, exact=True)
    expect(control).to_be_focused()
    press(page, "ArrowRight", 3)  # A → S → D → F
    expect(selected(page)).to_have_text("F")

    # Count trusted clicks so the global A shortcut cannot masquerade as native A.
    control.evaluate("""el => {
        el.dataset.testClicks = '0';
        el.addEventListener('click', event => {
            if (event.isTrusted) ++el.dataset.testClicks;
        });
    }""")
    page.keyboard.down(activation)
    page.keyboard.down(activation)  # A held key can send repeated keydowns.
    page.keyboard.up(activation)
    expect(selected(page)).to_have_text(cursor)
    expect(page.locator(".picker-value")).to_have_text(nickname)
    expect(control).to_have_attribute("data-test-clicks", "1")
    expect(control).to_be_focused()


@pytest.mark.parametrize("activation", ["Enter", "Space"])
def test_focused_back_control_activates_once(page, live_url, activation):
    seed_profile(live_url)
    page.goto(live_url)
    title = page.locator("#screen-title")
    expect(title).to_have_text("HI, ACE")
    search_pikachu(page)
    press(page, "Enter")  # With no button focused, global Enter opens the detail.
    expect(title).to_have_text("Pikachu")

    press(page, "Tab", 5)
    back = page.get_by_role("button", name="B — Back", exact=True)
    expect(back).to_be_focused()
    press(page, activation)
    expect(title).to_have_text("Catalog results")
    expect(selected(page)).to_have_text("Pikachu")
    expect(back).to_be_focused()
    press(page, "Escape")  # Global Escape still works while B is focused.
    expect(title).to_have_text("Search Pokémon")


def test_find_species_by_buttons(page, live_url):
    seed_profile(live_url)
    catalog_queries = []
    page.on(
        "request",
        lambda request: (
            catalog_queries.append(request.url)
            if "/pokemon?q=" in request.url
            else None
        ),
    )
    page.goto(live_url)
    title = page.locator("#screen-title")
    expect(title).to_have_text("HI, ACE")
    search_pikachu(page)
    assert catalog_queries == [f"{live_url}/api/v1/pokemon?q=P"]
    press(page, "Enter")
    expect(title).to_have_text("Pikachu")
    expect(page.locator("#lcd")).to_contain_text("No. 025")
    expect(page.locator("#lcd")).to_contain_text("Electric")
    press(page, "Escape")
    expect(selected(page)).to_have_text("Pikachu")
    press(page, "Escape")
    expect(title).to_have_text("Search Pokémon")
    expect(selected(page)).to_have_text("Done")
    press(page, "ArrowLeft")  # Del
    press(page, "Enter")
    press(page, "ArrowRight")  # Done submits blank (full dex)
    press(page, "Enter")
    expect(selected(page)).to_have_text("Bulbasaur")
    press(page, "ArrowDown", 6)  # Squirtle is index 6 of 12
    press(page, "Enter")
    expect(title).to_have_text("Squirtle")
    press(page, "Escape")
    expect(selected(page)).to_have_text(
        "Squirtle"
    )  # Nonzero cursor in a multi-row list


def test_empty_results_go_back(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    open_search(page)
    expect(selected(page)).to_have_text("A")
    press(page, "Enter")  # A, which matches none of the starter names
    pick_done(page)
    expect(page.locator("#lcd")).to_contain_text("No Pokémon found")
    expect(selected(page)).to_have_count(0)
    page.get_by_role("button", name="B — Back").click()
    expect(selected(page)).to_have_text("Done")


def test_server_loss_is_announced(browser, live_server):
    context = browser.new_context()
    try:
        page = context.new_page()
        with live_server() as url:
            seed_profile(url)
            page.goto(url)
            expect(page.locator("#screen-title")).to_have_text("HI, ACE")
            open_search(page)
        pick_done(page)
        expect(page.get_by_role("status")).to_have_text("Can't reach Pokédex server")
        press(page, "Escape")
        expect(page.locator("#screen-title")).to_have_text("Menu")
        expect(selected(page)).to_have_text("Search Pokémon")
    finally:
        context.close()


@pytest.mark.parametrize(
    ("size", "width", "height"), [("desktop", 1280, 800), ("mobile", 390, 844)]
)
def test_simulator_layout_and_touch(page, live_url, size, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.goto(live_url)
    expect(selected(page)).to_have_text("A")
    lcd = page.locator("#lcd")
    buttons = page.get_by_role("button")
    expect(buttons).to_have_count(6)
    expect(lcd.get_by_role("button")).to_have_count(0)
    box = lcd.bounding_box()
    assert box and abs(box["width"] * 144 / 160 - box["height"]) < 1
    if size == "desktop":
        assert box["width"] == 320 and box["height"] == 288
    for button in buttons.all():
        target = button.bounding_box()
        assert target and target["width"] >= 44 and target["height"] >= 44
        assert 0 <= target["x"] and target["x"] + target["width"] <= width
        assert 0 <= target["y"] and target["y"] + target["height"] <= height

    def capture(state):
        assert lcd.evaluate(
            "el => el.scrollHeight <= el.clientHeight && el.scrollWidth <= el.clientWidth"
        )
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        if directory := os.environ.get("POKEDEX_CAPTURE_DIR"):
            target = Path(directory) / f"{size}-{state}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            page.mouse.move(0, 0)
            page.screenshot(path=target)

    capture("onboarding")
    page.keyboard.press("Tab")
    up = page.get_by_role("button", name="Up", exact=True)
    expect(up).to_be_focused()
    assert up.evaluate("el => getComputedStyle(el).outlineStyle === 'solid'")
    press(page, "Tab")
    left = page.get_by_role("button", name="Left", exact=True)
    expect(left).to_be_focused()
    press(page, "Enter")
    expect(page.locator(".picker-value")).to_have_text("")
    expect(left).to_be_focused()
    capture("focused-left")
    a = page.get_by_role("button", name="A — Select")
    dpad = {
        name: page.get_by_role("button", name=name, exact=True)
        for name in ("Up", "Down", "Left", "Right")
    }

    def activate(button):
        (button.tap if size == "mobile" else button.click)()

    # Synthetic ACE on the QWERTY picker: A (row 1), C (row 2), E (row 0).
    for moves in ((), ("Down", "Right", "Right"), ("Up", "Up")):
        for move in moves:
            activate(dpad[move])
        activate(a)
    expect(page.locator(".picker-value")).to_have_text("ACE")
    pick_done(page, downs=3, rights=2)  # From E (row 0, column 2)
    expect(page.locator("#screen-title")).to_have_text("Favorite Pokémon")
    down = dpad["Down"]
    for _ in range(9):  # Full dex order: Pikachu is index 9 of 12
        activate(down)
    expect(selected(page)).to_have_text("Pikachu")
    activate(a)
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    wait_portrait(page)
    capture("home")
    page.reload()
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Menu")
    capture("menu")
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Search Pokémon")
    capture("picker-qwerty")
    press(page, "ArrowUp")
    press(page, "ArrowRight", 9)
    press(page, "Enter")  # Type P
    press(page, "ArrowDown", 3)
    expect(selected(page)).to_have_text("Done")
    press(page, "Enter")
    expect(selected(page)).to_have_text("Pikachu")
    result_sprites = page.locator("#lcd .rows img.result-sprite")
    expect(result_sprites).to_have_count(2)  # "P" matches Pikachu and Pichu
    for handle in result_sprites.element_handles():
        page.wait_for_function(
            "img => img.complete && img.naturalWidth > 0", arg=handle
        )
    capture("results")
    activate(a)
    expect(lcd).to_contain_text("No. 025")
    press(page, "ArrowRight")
    expect(active_tab(page)).to_have_text("Stats")
    expect(lcd).to_contain_text("SPEED")
    capture("detail-stats")
    press(page, "ArrowRight")
    expect(active_tab(page)).to_have_text("Evolution")
    expect(lcd).to_contain_text("Raichu")
    capture("detail-evolution")
    # Evolution → Raichu → its Forms tab (Raichu / Raichu Alola) and the form
    # detail, so the review can compare these lists with the search results.
    press(page, "ArrowDown")
    expect(selected(page)).to_have_text("Raichu")
    activate(a)
    expect(page.locator("#screen-title")).to_have_text("Raichu")
    press(page, "ArrowRight", 3)
    expect(active_tab(page)).to_have_text("Forms")
    expect(lcd).to_contain_text("FORMS")
    wait_sprites(page, 2)
    capture("detail-forms")
    press(page, "ArrowDown")
    expect(selected(page)).to_have_text("Raichu Alola")
    activate(a)
    expect(page.locator("#screen-title")).to_have_text("Raichu Alola")
    form_sprite = page.locator("#lcd .overview-sprite img")
    expect(form_sprite).to_be_visible()
    page.wait_for_function(
        "img => img.complete && img.naturalWidth > 0",
        arg=form_sprite.element_handle(),
    )
    capture("form-detail")
    activate(page.get_by_role("button", name="B — Back"))
    activate(page.get_by_role("button", name="B — Back"))
    expect(page.locator("#screen-title")).to_have_text("Pikachu")
    activate(page.get_by_role("button", name="B — Back"))
    expect(selected(page)).to_have_text("Pikachu")

    # Offline: sever the local API and try to open a result. The parent
    # screen and cursor stay; the detail placeholder offers A Retry / B Back.
    def sever(route):
        route.abort()

    page.context.route("**/api/v1/pokemon**", sever)
    activate(a)
    expect(lcd).to_contain_text("Could not load. A Retry")
    capture("offline")
    activate(page.get_by_role("button", name="B — Back"))
    expect(page.locator("#screen-title")).to_have_text("Catalog results")
    expect(selected(page)).to_have_text("Pikachu")
    page.context.unroute("**/api/v1/pokemon**", sever)
    activate(a)  # A on the result retries the open once the API is back
    expect(page.locator("#screen-title")).to_have_text("Pikachu")
    activate(page.get_by_role("button", name="B — Back"))
    expect(page.locator("#screen-title")).to_have_text("Catalog results")

    with httpx.Client(trust_env=False, timeout=2) as client:
        client.put(
            f"{live_url}/api/v1/profile", json={"nickname": "ACE", "favorite_id": 4}
        ).raise_for_status()
    page.reload()
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    expect(lcd).to_contain_text(re.compile("Charmander", re.IGNORECASE))
    wait_portrait(page)
    capture("home-charmander")

    # Bulbasaur's Overview carries the longest facts; capture it for review.
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Menu")
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Search Pokémon")
    pick_done(page, downs=3, rights=4)  # Blank search lists the full dex
    expect(selected(page)).to_have_text("Bulbasaur")
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Bulbasaur")
    expect(active_tab(page)).to_have_text("Overview")
    expect(lcd).to_contain_text("No. 001")
    overview_sprite = page.locator("#lcd .overview-sprite img")
    expect(overview_sprite).to_be_visible()
    page.wait_for_function(
        "img => img.complete && img.naturalWidth > 0",
        arg=overview_sprite.element_handle(),
    )
    capture("detail-overview")

    # Reduced motion swaps the hero sprite for its still first frame.
    page.emulate_media(reduced_motion="reduce")
    page.goto(live_url)
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    still = wait_portrait(page)
    expect(still).to_have_attribute("src", "/api/v1/sprite/4.png")
    capture("home-reduced-motion")


def assert_overview_fits(page):
    """Sprite box, facts and chips must all sit above the reserved footer."""
    lcd = page.locator("#lcd")
    footer_box = page.locator("#screen-footer").bounding_box()
    assert footer_box
    for selector in (".overview-sprite", ".overview-facts", ".overview-types"):
        box = page.locator(f"#lcd {selector}").bounding_box()
        assert box, selector
        assert box["y"] + box["height"] <= footer_box["y"] + 0.5, (
            f"{selector} overlaps the footer"
        )
    assert lcd.evaluate(
        "el => el.scrollHeight <= el.clientHeight && el.scrollWidth <= el.clientWidth"
    ), "#lcd scrolls"


CHAINS = [
    [(1, "Bulbasaur"), (2, "Ivysaur"), (3, "Venusaur")],
    [(4, "Charmander"), (5, "Charmeleon"), (6, "Charizard")],
    [(7, "Squirtle"), (8, "Wartortle"), (9, "Blastoise")],
    [(25, "Pikachu"), (26, "Raichu")],
]


@pytest.mark.parametrize(
    ("size", "width", "height"), [("desktop", 1280, 800), ("mobile", 390, 844)]
)
def test_all_species_overview_fits(page, live_url, size, width, height):
    seed_profile(live_url)
    page.set_viewport_size({"width": width, "height": height})
    page.goto(live_url)
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    open_search(page)
    pick_done(page, downs=3, rights=4)  # Blank search lists the full dex
    expect(page.locator("#screen-title")).to_have_text("Catalog results")
    for index, chain in enumerate(CHAINS):
        expect(selected(page)).to_have_text(chain[0][1])
        press(page, "Enter")
        depth = 1
        for offset, (species_id, name) in enumerate(chain):
            if offset:
                press(page, "ArrowRight", 2)
                expect(active_tab(page)).to_have_text("Evolution")
                press(page, "ArrowDown")  # The cursor starts on the species itself
                expect(selected(page)).to_have_text(name)
                press(page, "Enter")
                depth += 1
            expect(page.locator("#screen-title")).to_have_text(name)
            expect(active_tab(page)).to_have_text("Overview")
            expect(page.locator("#lcd")).to_contain_text(f"No. {species_id:03d}")
            assert_overview_fits(page)
        press(page, "Escape", depth)
        expect(page.locator("#screen-title")).to_have_text("Catalog results")
        if index + 1 < len(CHAINS):
            # Chain bases sit three apart in the full-dex list (1, 4, 7, 25).
            press(page, "ArrowDown", 3)


def test_detail_tab_announcements(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    search_pikachu(page)
    press(page, "Enter")
    expect(page.locator("#screen-title")).to_have_text("Pikachu")
    announcement = page.locator("#cursor-announcement")
    tabs = page.locator("#lcd .tabs .choice")
    expect(active_tab(page)).to_have_text("Overview")
    expect(announcement).to_contain_text("Overview")
    expect(tabs.nth(0)).to_have_attribute("aria-current", "true")
    expect(tabs.nth(1)).not_to_have_attribute("aria-current", "true")
    expect(tabs.nth(2)).not_to_have_attribute("aria-current", "true")

    before = announcement.text_content()
    press(page, "ArrowRight")
    expect(active_tab(page)).to_have_text("Stats")
    expect(announcement).to_contain_text("Stats")
    assert announcement.text_content() != before
    expect(tabs.nth(1)).to_have_attribute("aria-current", "true")
    expect(tabs.nth(0)).not_to_have_attribute("aria-current", "true")

    press(page, "ArrowLeft")
    expect(active_tab(page)).to_have_text("Overview")
    expect(announcement).to_contain_text("Overview")
    expect(tabs.nth(0)).to_have_attribute("aria-current", "true")
    expect(tabs.nth(1)).not_to_have_attribute("aria-current", "true")


def test_forms_tab_hidden_without_varieties(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    open_search(page)
    pick_done(page)
    expect(page.locator("#screen-title")).to_have_text("Catalog results")
    press(page, "Enter")  # Bulbasaur has a single variety
    expect(page.locator("#screen-title")).to_have_text("Bulbasaur")
    tabs = page.locator("#lcd .tabs .choice")
    expect(tabs).to_have_count(3)
    expect(page.locator("#lcd .tabs")).not_to_contain_text("Forms")
    press(page, "ArrowRight", 3)
    expect(active_tab(page)).to_have_text("Evolution")


def test_forms_tab_opens_alternate_form(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    open_search(page)
    pick_done(page)
    expect(page.locator("#screen-title")).to_have_text("Catalog results")
    press(page, "ArrowDown", 10)  # Bulbasaur → … → Pikachu → Raichu
    expect(selected(page)).to_have_text("Raichu")
    press(page, "Enter")
    title = page.locator("#screen-title")
    expect(title).to_have_text("Raichu")
    expect(page.locator("#lcd .tabs .choice")).to_have_count(4)
    press(page, "ArrowRight", 3)
    expect(active_tab(page)).to_have_text("Forms")
    lcd = page.locator("#lcd")
    expect(lcd).to_contain_text("FORMS")
    sprites = wait_sprites(page, 2)
    assert [sprites.nth(i).get_attribute("src") for i in range(2)] == [
        "/api/v1/sprite/26.gif",
        "/api/v1/sprite/10100.gif",
    ]
    expect(selected(page)).to_have_text("Raichu")
    press(page, "ArrowDown")
    expect(selected(page)).to_have_text("Raichu Alola")
    press(page, "Enter")
    expect(title).to_have_text("Raichu Alola")
    expect(lcd).to_contain_text("No. 10100")
    expect(lcd.locator('.type-chip[data-type="electric"]')).to_have_count(1)
    expect(lcd.locator('.type-chip[data-type="psychic"]')).to_have_count(1)
    press(page, "Escape")
    expect(title).to_have_text("Raichu")
    expect(active_tab(page)).to_have_text("Forms")
    expect(selected(page)).to_have_text("Raichu Alola")


def test_reduced_motion_uses_still_portrait(page, live_url):
    seed_profile(live_url)
    page.emulate_media(reduced_motion="reduce")
    page.goto(live_url)
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    portrait = wait_portrait(page)
    expect(portrait).to_have_attribute("src", "/api/v1/sprite/25.png")
    assert portrait.evaluate("img => img.naturalWidth > 0")

    page.emulate_media(reduced_motion="no-preference")
    animated = page.locator("#lcd img.portrait")
    expect(animated).to_have_attribute("src", "/api/v1/sprite/25.gif")
    page.wait_for_function(
        "img => img.complete && img.naturalWidth > 0",
        arg=animated.element_handle(),
    )


def test_home_type_chip_and_stat_bars(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    wait_portrait(page)
    lcd = page.locator("#lcd")

    # The type chip is coloured and iconified, never colour alone.
    chip = lcd.locator('.type-chip[data-type="electric"]')
    expect(chip).to_have_count(1)
    expect(chip).to_contain_text("Electric")
    icon = chip.locator(".type-icon")
    expect(icon).to_have_count(1)
    assert icon.evaluate("el => getComputedStyle(el).maskImage").endswith(
        '/static/icons/types/electric.svg")'
    )
    # The glyph inherits the chip ink via a mask.
    chip_ink = chip.evaluate("el => getComputedStyle(el).color")
    assert icon.evaluate("el => getComputedStyle(el).backgroundColor") == chip_ink
    assert (
        chip.evaluate("el => getComputedStyle(el).backgroundColor")
        == "rgb(250, 192, 0)"
    )

    # Pikachu's mini bars: HP 35, Attack 55, Speed 90.
    cells = lcd.locator(".stat-strip .stat-cell")
    expect(cells).to_have_count(3)
    for index, (label, value) in enumerate(
        (("HP", "35"), ("ATTACK", "55"), ("SPEED", "90"))
    ):
        cell = cells.nth(index)
        expect(cell.locator(".stat-label")).to_have_text(label)
        expect(cell.locator(".stat-value")).to_have_text(value)
    expect(lcd.locator(".stat-fill[data-stat]")).to_have_count(3)
    for stat in ("hp", "attack", "speed"):
        expect(lcd.locator(f'.stat-fill[data-stat="{stat}"]')).to_have_count(1)

    # The trainer nickname lives in the top bar only, never in the LCD.
    expect(lcd).not_to_contain_text("TRAINER")
    expect(lcd.locator(".hero-trainer")).to_have_count(0)


def test_result_sprites_load(page, live_url):
    seed_profile(live_url)
    page.goto(live_url)
    search_pikachu(page)  # "P" matches Pikachu and Pichu
    rows = page.locator("#lcd .rows .choice")
    expect(rows).to_have_count(2)
    expect(rows.nth(0)).to_contain_text("Pikachu")
    expect(rows.nth(1)).to_contain_text("Pichu")
    wait_sprites(page, 2)

    # A blank search lists the full dex; the LCD window shows five rows.
    press(page, "Escape")
    expect(selected(page)).to_have_text("Done")
    press(page, "ArrowLeft")  # Del clears the query
    press(page, "Enter")
    press(page, "ArrowRight")  # Done submits blank
    press(page, "Enter")
    expect(selected(page)).to_have_text("Bulbasaur")
    expect(page.locator("#lcd .rows .choice")).to_have_count(5)
    wait_sprites(page, 5)


def test_reduced_motion_uses_still_result_sprites(page, live_url):
    seed_profile(live_url)
    page.emulate_media(reduced_motion="reduce")
    page.goto(live_url)
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    portrait = wait_portrait(page)
    expect(portrait).to_have_attribute("src", "/api/v1/sprite/25.png")
    search_pikachu(page)
    for sprite in wait_sprites(page, 2).all():
        expect(sprite).to_have_attribute("src", re.compile(r"\.png$"))

    # Back to no-preference: re-running the search renders animated sprites.
    page.emulate_media(reduced_motion="no-preference")
    press(page, "Escape")  # Results → picker; the query is kept
    expect(page.locator("#screen-title")).to_have_text("Search Pokémon")
    press(page, "Enter")  # Done re-submits
    expect(selected(page)).to_have_text("Pikachu")
    for sprite in wait_sprites(page, 2).all():
        expect(sprite).to_have_attribute("src", re.compile(r"\.gif$"))
    press(page, "Escape", 3)  # Results → picker → Menu → hero
    expect(page.locator("#screen-title")).to_have_text("HI, ACE")
    expect(wait_portrait(page)).to_have_attribute("src", "/api/v1/sprite/25.gif")

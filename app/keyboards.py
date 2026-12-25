"""Inline keyboards for RentScope interactive Telegram flows."""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

POPULAR_NEIGHBORHOODS: list[str] = [
    "Bole",
    "Kazanchis",
    "Yeka",
    "Sarbet",
    "CMC",
    "Gerji",
    "Ayat",
    "Lebu",
    "Old Airport",
    "Megenagna",
]


def build_main_menu_keyboard(*, webapp_url: str = "") -> InlineKeyboardMarkup:
    """Main interactive menu displayed on /start and Main Menu."""
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton("🏠 Find a Home", callback_data="menu:find"),
            InlineKeyboardButton("🔍 Search Rentals", callback_data="menu:search"),
        ],
        [
            InlineKeyboardButton("💰 Analyze Rental Price", callback_data="menu:analyze"),
            InlineKeyboardButton("ℹ️ How It Works", callback_data="menu:how"),
        ],
    ]
    if webapp_url:
        rows.append(
            [
                InlineKeyboardButton(
                    "📱 Open RentScope Mini App",
                    web_app=WebAppInfo(url=webapp_url),
                )
            ]
        )
    return InlineKeyboardMarkup(rows)


def build_neighborhood_keyboard() -> InlineKeyboardMarkup:
    """Step 1 of guided home finder: choose a neighborhood."""
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(POPULAR_NEIGHBORHOODS), 2):
        pair = POPULAR_NEIGHBORHOODS[i : i + 2]
        rows.append(
            [
                InlineKeyboardButton(name, callback_data=f"find:nb:{name}")
                for name in pair
            ]
        )
    rows.append(
        [InlineKeyboardButton("🌍 All Addis Ababa", callback_data="find:nb:ANY")]
    )
    rows.append(
        [
            InlineKeyboardButton("⬅️ Back", callback_data="menu:home"),
            InlineKeyboardButton("✖️ Cancel", callback_data="nav:cancel"),
        ]
    )
    return InlineKeyboardMarkup(rows)


def build_budget_keyboard() -> InlineKeyboardMarkup:
    """Step 2 of guided home finder: choose maximum monthly budget in ETB."""
    rows = [
        [
            InlineKeyboardButton("Under 25,000 ETB", callback_data="find:budget:25000"),
            InlineKeyboardButton("Under 50,000 ETB", callback_data="find:budget:50000"),
        ],
        [
            InlineKeyboardButton("Under 100,000 ETB", callback_data="find:budget:100000"),
            InlineKeyboardButton("Under 200,000 ETB", callback_data="find:budget:200000"),
        ],
        [InlineKeyboardButton("💸 Any Budget", callback_data="find:budget:ANY")],
        [
            InlineKeyboardButton("⬅️ Back", callback_data="find:step:neighborhood"),
            InlineKeyboardButton("✖️ Cancel", callback_data="nav:cancel"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def build_bedrooms_keyboard() -> InlineKeyboardMarkup:
    """Step 3 of guided home finder: choose bedroom count."""
    rows = [
        [
            InlineKeyboardButton("Studio (0)", callback_data="find:br:0"),
            InlineKeyboardButton("1 Bedroom", callback_data="find:br:1"),
        ],
        [
            InlineKeyboardButton("2 Bedrooms", callback_data="find:br:2"),
            InlineKeyboardButton("3+ Bedrooms", callback_data="find:br:3"),
        ],
        [InlineKeyboardButton("🛏️ Any Bedrooms", callback_data="find:br:ANY")],
        [
            InlineKeyboardButton("⬅️ Back", callback_data="find:step:budget"),
            InlineKeyboardButton("✖️ Cancel", callback_data="nav:cancel"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def build_search_examples_keyboard() -> InlineKeyboardMarkup:
    """Quick clickable search shortcuts plus navigation."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "Bole under 50k ETB", callback_data="qsearch:bole_50k"
                ),
                InlineKeyboardButton(
                    "2BR in Kazanchis", callback_data="qsearch:kazanchis_2br"
                ),
            ],
            [
                InlineKeyboardButton(
                    "Apartments in CMC", callback_data="qsearch:cmc_apt"
                ),
                InlineKeyboardButton(
                    "Bole under 25k ETB", callback_data="qsearch:bole_25k"
                ),
            ],
            [
                InlineKeyboardButton("🏠 Main Menu", callback_data="menu:home"),
                InlineKeyboardButton("✖️ Cancel", callback_data="nav:cancel"),
            ],
        ]
    )


def build_navigation_keyboard(*, include_restart: bool = True) -> InlineKeyboardMarkup:
    """Simple Back / Restart / Main Menu navigation keyboard."""
    row = [InlineKeyboardButton("🏠 Main Menu", callback_data="menu:home")]
    if include_restart:
        row.append(InlineKeyboardButton("🔄 Start Over", callback_data="nav:restart"))
    row.append(InlineKeyboardButton("✖️ Cancel", callback_data="nav:cancel"))
    return InlineKeyboardMarkup([row])


def build_search_pagination_keyboard(
    *,
    total: int,
    shown_count: int,
    has_more: bool,
    webapp_url: str = "",
) -> InlineKeyboardMarkup:
    """Pagination controls so users can browse EVERY matching listing."""
    rows: list[list[InlineKeyboardButton]] = []
    if has_more:
        remaining = max(0, total - shown_count)
        rows.append(
            [
                InlineKeyboardButton(
                    f"📄 Show More ({remaining:,} remaining)",
                    callback_data="page:next",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton("🔄 Modify Search", callback_data="menu:find"),
            InlineKeyboardButton("🔍 New Search", callback_data="menu:search"),
        ]
    )
    rows.append([InlineKeyboardButton("🏠 Main Menu", callback_data="menu:home")])
    if webapp_url:
        rows.append(
            [
                InlineKeyboardButton(
                    "📱 Open RentScope Mini App",
                    web_app=WebAppInfo(url=webapp_url),
                )
            ]
        )
    return InlineKeyboardMarkup(rows)

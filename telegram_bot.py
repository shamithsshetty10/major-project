import json
import time
import logging
import re
from datetime import datetime
from telegram import (
    Update, 
    InlineKeyboardButton, 
    InlineKeyboardMarkup,
    BotCommand
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
    ConversationHandler
)
from dexscreener_module import fetch_latest_tokens, fetch_token_details
from rugcheck_module import fetch_rugcheck_report

# Enable logging
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# Conversation states
(
    SETTINGS, MIN_FDV, MAX_INITIAL_FDV, MIN_LIQ, MIN_VOL, VOL_TIME, MIN_LOCKED, 
    TOP_HOLDERS, TOP_HOLDER_COUNT, MAX_INSIDERS, MINTABLE, 
    FREEZABLE, MUTABLE
) = range(13)

# Load/save data functions
def load_displayed_tokens():
    try:
        with open("displayed_tokens.json", "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []

def save_displayed_tokens(tokens):
    with open("displayed_tokens.json", "w") as f:
        json.dump(tokens, f)

def load_user_data():
    try:
        with open("user_data.json", "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def save_user_data(data):
    with open("user_data.json", "w") as f:
        json.dump(data, f)

# Command handlers
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    welcome_msg = (
        f"👋 Welcome {user.mention_html()} to Solana Memecoin Finder!\n\n"
        "🔍 I'll help you find new Solana memecoins based on your criteria.\n\n"
        "📌 Available commands:\n"
        "/start - Show this message\n"
        "/settings - Configure scan filters\n"
        "/scan - Start scanning for memecoins\n"
        "/stop - Stop scanning\n\n"
        "💡 How to use:\n"
        "1. Set your filters with /settings\n"
        "2. Start scanning with /scan\n"
        "3. Paste any token CA to get instant analysis"
    )
    await update.message.reply_html(welcome_msg)
    return ConversationHandler.END

async def settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    user_data = load_user_data()
    
    # Initialize user settings if not exists
    if user_id not in user_data:
        user_data[user_id] = {
            "min_fdv": 0,
            "max_initial_fdv": 100000,
            "min_liq": 0,
            "min_vol": 0,
            "vol_time": "h24",
            "min_locked": 0,
            "top_holders_pct": 100,
            "top_holder_count": 20,
            "max_insiders": 100,
            "mintable": False,
            "freezable": False,
            "mutable": False
        }
        save_user_data(user_data)
    
    keyboard = [
        [InlineKeyboardButton(f"Min FDV: ${user_data[user_id]['min_fdv']:,.0f}", callback_data="min_fdv")],
        [InlineKeyboardButton(f"Max FDV: ${user_data[user_id].get('max_initial_fdv', 100000):,.0f}", callback_data="max_initial_fdv")],
        [InlineKeyboardButton(f"Min Liquidity: ${user_data[user_id]['min_liq']:,.0f}", callback_data="min_liq")],
        [InlineKeyboardButton(f"Min Volume ({user_data[user_id]['vol_time']}): ${user_data[user_id]['min_vol']:,.0f}", callback_data="min_vol")],
        [InlineKeyboardButton(f"Min Locked %: {user_data[user_id]['min_locked']}%", callback_data="min_locked")],
        [InlineKeyboardButton(f"Top {user_data[user_id]['top_holder_count']} Holders %: ≤{user_data[user_id]['top_holders_pct']}%", callback_data="top_holders")],
        [InlineKeyboardButton(f"Max Insider Networks: {user_data[user_id]['max_insiders']}", callback_data="max_insiders")],
        [
            InlineKeyboardButton(
                f"Mintable: {'🔴' if user_data[user_id]['mintable'] else '🟢'}", 
                callback_data="mintable"
            ),
            InlineKeyboardButton(
                f"Freezable: {'🔴' if user_data[user_id]['freezable'] else '🟢'}", 
                callback_data="freezable"
            ),
            InlineKeyboardButton(
                f"Mutable: {'🔴' if user_data[user_id]['mutable'] else '🟢'}", 
                callback_data="mutable"
            )
        ],
        [InlineKeyboardButton("❌ Clear Filters", callback_data="clear_filters")],
        [InlineKeyboardButton("◀️ Back to Main", callback_data="back")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    if update.message:
        await update.message.reply_text("⚙️ Filter Settings:", reply_markup=reply_markup)
    elif update.callback_query:
        await update.callback_query.edit_message_text("⚙️ Filter Settings:", reply_markup=reply_markup)

    return SETTINGS

async def settings_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = str(query.from_user.id)
    data = query.data
    
    if data == "back":
        await query.edit_message_text("Returning to main menu...")
        return ConversationHandler.END
    
    user_data = load_user_data()
    user_settings = user_data.get(user_id, {})
    
    if data == "clear_filters":
        # Reset to default values
        user_data[user_id] = {
            "min_fdv": 0,
            "min_liq": 0,
            "min_vol": 0,
            "vol_time": "h24",
            "min_locked": 0,
            "top_holders_pct": 100,
            "top_holder_count": 20,
            "max_insiders": 100,
            "mintable": False,
            "freezable": False,
            "mutable": False
        }
        save_user_data(user_data)
        await query.edit_message_text("✅ All filters have been cleared!")
        return await settings(update, context)
    
    # Toggle boolean settings
    if data in ["mintable", "freezable", "mutable"]:
        user_settings[data] = not user_settings.get(data, False)
        user_data[user_id] = user_settings
        save_user_data(user_data)
        return await settings(update, context)
    
    # Set state based on button pressed
    state = None
    prompt = ""
    
    if data == "min_fdv":
        state = MIN_FDV
        prompt = "💵 Enter mmum FDV (USD):"
    elif data == "max_initial_fdv":
        state = MAX_INITIAL_FDV
        prompt = "💸 Enter max FDV (USD):"
    elif data == "min_liq":
        state = MIN_LIQ
        prompt = "💧 Enter mmum liquidity (USD):"
    elif data == "min_vol":
        state = MIN_VOL
        prompt = "📊 Enter mmum volume (USD):"
    elif data == "vol_time":
        state = VOL_TIME
        prompt = "⏱ Enter volume time frame (m5, h1, h6, h24):"
    elif data == "min_locked":
        state = MIN_LOCKED
        prompt = "🔒 Enter mmum locked liquidity percentage (0-100):"
    elif data == "top_holders":
        state = TOP_HOLDERS
        prompt = "👥 Enter maximum top holders percentage (0-100):"
    elif data == "top_holder_count":
        state = TOP_HOLDER_COUNT
        prompt = "🔢 Enter number of top holders to consider:"
    elif data == "max_insiders":
        state = MAX_INSIDERS
        prompt = "🕵️ Enter maximum number of insider networks:"
    
    if state is not None:
        context.user_data['setting'] = data
        await query.edit_message_text(prompt)
        return state
    
    return SETTINGS

async def min_fdv_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    text = update.message.text
    
    try:
        value = float(text)
        if value < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Invalid input. Please enter a positive number.")
        return MIN_FDV
    
    user_data = load_user_data()
    user_data[user_id]["min_fdv"] = value
    save_user_data(user_data)
    await update.message.reply_text(f"✅ Min FDV set to ${value:,.0f}")
    return await settings(update, context)

async def max_initial_fdv_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    try:
        value = float(update.message.text)
        if value < 0:
            raise ValueError
        user_data = load_user_data()
        user_data[user_id]["max_initial_fdv"] = value
        save_user_data(user_data)
        await update.message.reply_text(f"✅ Max FDV set to ${value:,.0f}")
    except ValueError:
        await update.message.reply_text("❌ Invalid input. Please enter a positive number.")
        return MAX_INITIAL_FDV
    return await settings(update, context)

async def min_liq_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    text = update.message.text
    
    try:
        value = float(text)
        if value < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Invalid input. Please enter a positive number.")
        return MIN_LIQ
    
    user_data = load_user_data()
    user_data[user_id]["min_liq"] = value
    save_user_data(user_data)
    await update.message.reply_text(f"✅ Min liquidity set to ${value:,.0f}")
    return await settings(update, context)

async def min_vol_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    text = update.message.text
    
    try:
        value = float(text)
        if value < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Invalid input. Please enter a positive number.")
        return MIN_VOL
    
    user_data = load_user_data()
    user_data[user_id]["min_vol"] = value
    save_user_data(user_data)
    await update.message.reply_text(f"✅ Min volume set to ${value:,.0f}")
    await update.message.reply_text("⏱ Enter volume time frame (m5, h1, h6, h24):")
    return VOL_TIME

async def vol_time_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    text = update.message.text.lower()
    
    valid_timeframes = ["m5", "h1", "h6", "h24"]
    if text not in valid_timeframes:
        await update.message.reply_text("❌ Invalid timeframe. Please use m5, h1, h6, or h24.")
        return VOL_TIME
    
    user_data = load_user_data()
    user_data[user_id]["vol_time"] = text
    save_user_data(user_data)
    await update.message.reply_text(f"✅ Volume timeframe set to {text}")
    return await settings(update, context)

async def min_locked_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    text = update.message.text
    
    try:
        value = float(text)
        if not (0 <= value <= 100):
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Invalid input. Please enter a percentage between 0-100.")
        return MIN_LOCKED
    
    user_data = load_user_data()
    user_data[user_id]["min_locked"] = value
    save_user_data(user_data)
    await update.message.reply_text(f"✅ Min locked liquidity set to {value}%")
    return await settings(update, context)

async def top_holders_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    text = update.message.text
    
    try:
        value = float(text)
        if not (0 <= value <= 100):
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Invalid input. Please enter a percentage between 0-100.")
        return TOP_HOLDERS
    
    user_data = load_user_data()
    user_data[user_id]["top_holders_pct"] = value
    save_user_data(user_data)
    await update.message.reply_text(f"✅ Max top holders percentage set to {value}%")
    await update.message.reply_text("🔢 Enter number of top holders to consider:")
    return TOP_HOLDER_COUNT


async def top_holder_count_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    text = update.message.text
    
    try:
        value = int(text)
        if value <= 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Invalid input. Please enter a positive integer.")
        return TOP_HOLDER_COUNT
    
    user_data = load_user_data()
    user_data[user_id]["top_holder_count"] = value
    save_user_data(user_data)
    await update.message.reply_text(f"✅ Top holder count set to {value}")
    return await settings(update, context)

async def max_insiders_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.message.from_user.id)
    text = update.message.text
    
    try:
        value = int(text)
        if value < 0:
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Invalid input. Please enter a non-negative integer.")
        return MAX_INSIDERS
    
    user_data = load_user_data()
    user_data[user_id]["max_insiders"] = value
    save_user_data(user_data)
    await update.message.reply_text(f"✅ Max insider networks set to {value}")
    return await settings(update, context)

async def scan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    
    if 'scan_job' in context.chat_data:
        await update.message.reply_text("🔄 Scan is already running!")
        return
    
    # Check if user has configured settings
    user_data = load_user_data()
    if user_id not in user_data:
        await update.message.reply_text("⚠️ Please configure your filters with /settings first!")
        return
    
    context.chat_data['scan_job'] = context.job_queue.run_repeating(
        scan_job, 
        interval=60, 
        first=0,
        chat_id=update.effective_chat.id,
        user_id=user_id,
        name=f"scan_{user_id}"
    )
    await update.message.reply_text("🔍 Scanning started! I'll notify you of new tokens.")

async def stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if 'scan_job' in context.chat_data:
        context.chat_data['scan_job'].schedule_removal()
        del context.chat_data['scan_job']
        await update.message.reply_text("⏹ Scanning stopped.")
    else:
        await update.message.reply_text("❌ No active scan to stop.")

async def handle_ca(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ca = update.message.text.strip()
    # Basic validation for Solana token address
    if not re.match(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$", ca):
        await update.message.reply_text("❌ Invalid token address format. Please enter a valid Solana token address.")
        return
    
    await analyze_token(update, context, ca, store=False)

async def analyze_token(update: Update, context: ContextTypes.DEFAULT_TYPE, ca: str, store: bool = True):
    # Get user filters if available
    user_id = str(update.effective_user.id)
    user_data = load_user_data()
    filters = user_data.get(user_id, {})
    
    # Show loading message
    if isinstance(update, Update) and update.message:
        msg = await update.message.reply_text("🔍 Analyzing token...")
    else:
        msg = await update.callback_query.message.reply_text("🔍 Analyzing token...")
    
    # Fetch token details
    details = fetch_token_details(ca)
    if not details:
        await msg.edit_text("❌ Failed to fetch token details. Please check the token address.")
        return
    
    # Fetch Rugcheck report
    report = fetch_rugcheck_report(ca)
    if not report:
        await msg.edit_text("❌ Failed to fetch security report. Please try again later.")
        return
    
    # Display token
    await display_token(
        context.bot, 
        msg.chat_id, 
        {
            "tokenAddress": ca,
            "url": f"https://dexscreener.com/solana/{ca}",
            "links": []
        },
        details, 
        report, 
        filters,
        refreshable=True
    )
    
    # Store token if requested
    if store:
        displayed = load_displayed_tokens()
        displayed.append({
            "name": details.get("baseToken", {}).get("name", "Unknown"),
            "fdv": details.get("fdv", 0),
            "ca": ca,
            "timestamp": time.time()
        })
        save_displayed_tokens(displayed)

async def refresh_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    # Extract token CA from callback data (format: refresh_CA)
    ca = query.data.replace("refresh_", "")
    
    # Edit message to show refreshing
    await query.edit_message_text("🔄 Refreshing token data...")
    
    # Re-analyze token
    await analyze_token(update, context, ca, store=False)

def calculate_top_holders_pct(report, top_holder_count):
    # Get all liquidity pool addresses from markets
    token_mint = report.get("mint", "")
    excluded_addresses = set()
    
    # Always exclude burn address
    excluded_addresses.add("11111111111111111111111111111111")
    
    # Add all LP vault addresses from markets
    for market in report.get("markets", []):
        if market.get("mintA") == token_mint:
            liq_address = market.get("liquidityA")
            if liq_address:
                excluded_addresses.add(liq_address)
                
        if market.get("mintB") == token_mint:
            liq_address = market.get("liquidityB")
            if liq_address:
                excluded_addresses.add(liq_address)
    
    # Also exclude lockers that are burned
    for locker in report.get("lockers", {}).values():
        locker_address = locker.get("tokenAccount")
        if locker_address == "11111111111111111111111111111111":
            excluded_addresses.add(locker_address)
    
    # Calculate top holders percentage excluding excluded addresses
    top_holders = report.get("topHolders", [])[:top_holder_count]
    top_holders_pct = 0.0
    
    for holder in top_holders:
        holder_address = holder.get("address")
        if holder_address and holder_address not in excluded_addresses:
            pct = holder.get("pct", 0)
            if isinstance(pct, (int, float)):
                top_holders_pct += pct
            elif isinstance(pct, str):
                try:
                    top_holders_pct += float(pct)
                except ValueError:
                    pass
    
    return top_holders_pct

def apply_dexscreener_filters(details, filters):
    volume_key = f"{filters.get('vol_time', 'h24')}"  # Default to h24
    volume = details.get("volume", {}).get(volume_key, 0)
    
    return (
        details.get("fdv", 0) >= filters.get("min_fdv", 0) and 
        details.get("fdv", 0) <= filters.get("max_initial_fdv", 0) and
        details.get("liquidity", {}).get("usd", 0) >= filters.get("min_liq", 0) and
        volume >= filters.get("min_vol", 0)
    )

def apply_rugcheck_filters(report, filters):
    # Calculate locked liquidity percentage
    markets = report.get("markets", []) or []
    lp_locked_usd_total = sum(market.get("lp", {}).get("lpLockedUSD", 0) for market in markets)
    total_market_liquidity = report.get("totalMarketLiquidity", 0) or 1  # Avoid division by zero
    locked_pct = (lp_locked_usd_total / total_market_liquidity) * 100 if total_market_liquidity else 0
    
    # Top holders percentage
    top_holder_count = int(filters.get("top_holder_count", 20))
    top_holders_pct = calculate_top_holders_pct(report, top_holder_count)

    # Insider networks - handle missing/None case
    insider_networks = report.get("insiderNetworks", [])
    num_insiders = len(insider_networks) if isinstance(insider_networks, list) else 0

    # Authority checks
    mint_authority = bool(report.get("mintAuthority"))
    freeze_authority = bool(report.get("freezeAuthority"))
    mutable = bool(report.get("tokenMeta", {}).get("mutable", False))
    
    # Apply filters
    return (
        locked_pct >= filters.get("min_locked", 0) and
        top_holders_pct <= float(filters.get("top_holders_pct", 100)) and
        num_insiders <= filters.get("max_insiders", 100) and
        (not filters.get("mintable", False) or not mint_authority) and
        (not filters.get("freezable", False) or not freeze_authority) and
        (not filters.get("mutable", False) or not mutable)
    )


async def display_token(bot, chat_id, token, details, report, filters, refreshable=False):
    # Extract token info
    name = details.get("baseToken", {}).get("name", "Unknown")
    symbol = details.get("baseToken", {}).get("symbol", "UNKNOWN")
    ca = token.get("tokenAddress")
    
    # Extract links
    links = {}
    for link in token.get("links", []):
        if "type" in link:
            links[link["type"]] = link["url"]
        elif "label" in link and link["label"].lower() in ["website", "twitter", "telegram"]:
            links[link["label"].lower()] = link["url"]
    
    # Format links
    website = links.get("website", "❌")
    twitter = links.get("twitter", "❌")
    telegram = links.get("telegram", "❌")
    
    # Rugcheck data
    markets = report.get("markets", []) or []
    lp_locked_usd_total = sum(market.get("lp", {}).get("lpLockedUSD", 0) for market in markets)
    total_market_liquidity = report.get("totalMarketLiquidity", 0) or 1
    locked_pct = (lp_locked_usd_total / total_market_liquidity) * 100
    
    top_holder_count = filters.get("top_holder_count", 20)
    top_holders_pct = calculate_top_holders_pct(report, top_holder_count)
    
    # Insider networks handling
    insider_networks = report.get("insiderNetworks", [])
    num_insiders = len(insider_networks) if isinstance(insider_networks, list) else 0
    
    risks = report.get("risks", [])
    risks_text = "\n".join([
        f"⚠️ {risk.get('name', 'Risk')}: {risk.get('description', 'No description')}"
        for risk in risks
    ]) if risks else "✅ No significant risks detected"
    
    # Format message
    message = (
        f"✨ <b>{name} ({symbol})</b> ✨\n\n"
        f"<b>CA:</b> <code>{ca}</code>\n\n"
        f"🌐 <b>Website:</b> {website if website != '❌' else '❌'}\n"
        f"🐦 <b>Twitter:</b> {twitter if twitter != '❌' else '❌'}\n"
        f"📢 <b>Telegram:</b> {telegram if telegram != '❌' else '❌'}\n\n"
        f"💰 <b>FDV:</b> ${details.get('fdv', 0):,.0f}\n"
        f"💧 <b>Liquidity:</b> ${details.get('liquidity', {}).get('usd', 0):,.0f}\n"
        f"📊 <b>Volume ({filters.get('vol_time', 'h24')}):</b> ${details.get('volume', {}).get(f'{filters.get('vol_time', 'h24')}', 0):,.0f}\n"
        f"🔒 <b>Locked Liquidity:</b> {locked_pct:.2f}%\n"
        f"👥 <b>Top {top_holder_count} Holders:</b> {top_holders_pct:.2f}%\n"
        f"🕵️ <b>Insider Networks:</b> {num_insiders}\n"
        f"📈 <b>Rugcheck Score:</b> {report.get('score_normalised', 'N/A')}\n\n"
        f"⚙️ <b>Authority Checks:</b>\n"
        f"  Mintable: {'🔴' if report.get('mintAuthority') else '🟢'}\n"
        f"  Freezable: {'🔴' if report.get('freezeAuthority') else '🟢'}\n"
        f"  Mutable: {'🔴' if report.get('tokenMeta', {}).get('mutable', False) else '🟢'}\n\n"
        f"<b>Risks:</b>\n{risks_text}\n\n"
        f"<a href='{token.get('url', '')}'>📈 View Chart</a>"
        f"<a href='https://t.me/diomedes_trojanbot?start=d-raybot-{ca}'>💰 Buy Token</a>"
    )
    
    # Create keyboard
    keyboard = []
    if refreshable:
        keyboard.append([InlineKeyboardButton("🔄 Refresh", callback_data=f"refresh_{ca}")])
    
    await bot.send_message(
        chat_id=chat_id,
        text=message,
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=InlineKeyboardMarkup(keyboard) if keyboard else None
    )

async def scan_job(context: ContextTypes.DEFAULT_TYPE):
    job = context.job
    user_id = job.user_id
    chat_id = job.chat_id
    
    user_data = load_user_data()
    filters = user_data.get(str(user_id), {})
    if not filters:
        logger.warning(f"No filters found for user {user_id}")
        return
    
    displayed = load_displayed_tokens()
    displayed_cas = [t['ca'] for t in displayed]
    
    tokens = fetch_latest_tokens()
    if not tokens:
        logger.info("No tokens fetched from Dexscreener")
        return
    
    new_tokens = [t for t in tokens if t.get("tokenAddress") not in displayed_cas]
    
    logger.info(f"Found {len(new_tokens)} new tokens to process")
    
    # Process max 4 tokens per second to respect Rugcheck rate limit
    for token in new_tokens[:120]:  # Max 120 tokens per minute (60/min * 2 jobs)
        token_address = token.get("tokenAddress")
        
        # Skip if invalid address
        if not token_address:
            continue
            
        details = fetch_token_details(token_address)
        if not details:
            continue
        
        # Apply Dexscreener filters
        if not apply_dexscreener_filters(details, filters):
            continue
        
        # Fetch Rugcheck report with rate limiting
        report = fetch_rugcheck_report(token_address)
        if not report:
            continue
        
        # Apply Rugcheck filters
        if not apply_rugcheck_filters(report, filters):
            continue
        
        # Token passed all filters - display it
        await display_token(context.bot, chat_id, token, details, report, filters)
        
        # Add to displayed tokens
        displayed.append({
            "name": details.get("baseToken", {}).get("name", "Unknown"),
            "fdv": details.get("fdv", 0),
            "ca": token_address,
            "timestamp": time.time(),
            "datetime": datetime.now().isoformat()
        })
        save_displayed_tokens(displayed)
        
        # Respect Rugcheck rate limit (4/sec)
        time.sleep(0.25)

def main():
    # Create the Application
    application = Application.builder().token("7917013037:AAHwdU9tQbq79S9uAVfWqJChlL8RtWvenoc").build()
    
    # Add commands
    commands = [
        BotCommand("start", "Start the bot"),
        BotCommand("settings", "Configure filters"),
        BotCommand("scan", "Start scanning"),
        BotCommand("stop", "Stop scanning")
    ]
    application.bot.set_my_commands(commands)
    
    # Conversation handler for settings
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("settings", settings)],
        states={
            SETTINGS: [CallbackQueryHandler(settings_handler)],
            MIN_FDV: [MessageHandler(filters.TEXT & ~filters.COMMAND, min_fdv_handler)],
            MAX_INITIAL_FDV: [MessageHandler(filters.TEXT & ~filters.COMMAND, max_initial_fdv_handler)],
            MIN_LIQ: [MessageHandler(filters.TEXT & ~filters.COMMAND, min_liq_handler)],
            MIN_VOL: [MessageHandler(filters.TEXT & ~filters.COMMAND, min_vol_handler)],
            VOL_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, vol_time_handler)],
            MIN_LOCKED: [MessageHandler(filters.TEXT & ~filters.COMMAND, min_locked_handler)],
            TOP_HOLDERS: [MessageHandler(filters.TEXT & ~filters.COMMAND, top_holders_handler)],
            TOP_HOLDER_COUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, top_holder_count_handler)],
            MAX_INSIDERS: [MessageHandler(filters.TEXT & ~filters.COMMAND, max_insiders_handler)],
        },
        fallbacks=[
            CommandHandler("start", start),
            CommandHandler("settings", settings),
            CallbackQueryHandler(settings_handler)
        ],
        map_to_parent={
            ConversationHandler.END: ConversationHandler.END,
        }
    )
    
    # Add handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(conv_handler)
    application.add_handler(CommandHandler("scan", scan))
    application.add_handler(CommandHandler("stop", stop))
    
    # Handle token CA inputs
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_ca))
    
    # Handle refresh button
    application.add_handler(CallbackQueryHandler(refresh_handler, pattern=r"^refresh_"))
    
    # Start the bot
    application.run_polling()

if __name__ == "__main__":
    main()
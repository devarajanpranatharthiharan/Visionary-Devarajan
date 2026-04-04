import os
import re
import json
import time
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from groq import Groq

# =========================================================
# PAGE CONFIG
# =========================================================
st.set_page_config(
    page_title="YouTube AI Analyzer Pro",
    page_icon="🎬",
    layout="wide"
)

# =========================================================
# LOAD ENV
# =========================================================
load_dotenv(dotenv_path=".env")
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()

# =========================================================
# STYLING
# =========================================================
st.markdown("""
<style>
.stApp {
    background:
        radial-gradient(circle at top left, rgba(91, 141, 239, 0.16), transparent 30%),
        radial-gradient(circle at top right, rgba(145, 70, 255, 0.12), transparent 28%),
        linear-gradient(135deg, #07111f 0%, #0c1527 45%, #121a2b 100%);
    color: white;
}

.block-container {
    max-width: 1450px;
    padding-top: 1rem;
    padding-bottom: 2rem;
}

.hero-card {
    background: linear-gradient(135deg, rgba(255,255,255,0.08), rgba(255,255,255,0.04));
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 24px;
    padding: 1.4rem 1.5rem;
    margin-bottom: 1rem;
    box-shadow: 0 14px 40px rgba(0,0,0,0.28);
    backdrop-filter: blur(12px);
}

.glass-card {
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.1);
    border-radius: 20px;
    padding: 1rem 1rem;
    margin-bottom: 1rem;
    box-shadow: 0 10px 30px rgba(0,0,0,0.22);
    backdrop-filter: blur(10px);
}

.kpi-card {
    background: linear-gradient(135deg, rgba(255,255,255,0.09), rgba(255,255,255,0.04));
    border: 1px solid rgba(255,255,255,0.10);
    border-radius: 20px;
    padding: 1rem;
    min-height: 115px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.22);
}

.kpi-label {
    color: #b8c3d9;
    font-size: 0.92rem;
    margin-bottom: 0.3rem;
}

.kpi-value {
    color: white;
    font-size: 1.8rem;
    font-weight: 800;
    line-height: 1.1;
}

.kpi-sub {
    color: #98a8c3;
    font-size: 0.82rem;
    margin-top: 0.35rem;
}

.section-title {
    color: white;
    font-size: 1.08rem;
    font-weight: 700;
    margin-bottom: 0.7rem;
}

.stTextInput input {
    color: black !important;
    background-color: white !important;
    border-radius: 12px !important;
}

.stButton > button {
    background: linear-gradient(135deg, #1a1f2e, #2a3145) !important;
    color: white !important;
    border-radius: 14px !important;
    border: 1px solid rgba(255,255,255,0.08) !important;
    font-weight: 700 !important;
    box-shadow: 0 0 14px rgba(80,150,255,0.25);
    transition: 0.25s ease;
}

.stButton > button:hover {
    background: linear-gradient(135deg, #2f3a5a, #3f4b6e) !important;
    transform: translateY(-1px);
}

.comment-box {
    background: rgba(255,255,255,0.05);
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 14px;
    padding: 0.85rem;
    margin-bottom: 0.7rem;
}

.small-muted {
    color: #9ca9c0;
    font-size: 0.88rem;
}

.pill {
    display: inline-block;
    padding: 0.28rem 0.6rem;
    margin-right: 0.35rem;
    margin-bottom: 0.35rem;
    border-radius: 999px;
    background: rgba(255,255,255,0.08);
    border: 1px solid rgba(255,255,255,0.12);
    font-size: 0.8rem;
}
</style>
""", unsafe_allow_html=True)

# =========================================================
# UTILS
# =========================================================
def format_int(n):
    try:
        return f"{int(n):,}"
    except Exception:
        return str(n)

def safe_div(a, b):
    return a / b if b else 0

def clean_text(text: str) -> str:
    text = re.sub(r"<.*?>", "", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text

def extract_video_id(url: str):
    value = (url or "").strip()

    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return value

    parsed = urlparse(value)
    host = parsed.netloc.lower().replace("www.", "")

    if host == "youtu.be":
        candidate = parsed.path.strip("/").split("/")[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
            return candidate

    if "youtube.com" in host:
        query_id = parse_qs(parsed.query).get("v", [None])[0]
        if query_id and re.fullmatch(r"[A-Za-z0-9_-]{11}", query_id):
            return query_id

        path_parts = [p for p in parsed.path.split("/") if p]
        if len(path_parts) >= 2 and path_parts[0] in {"shorts", "embed", "live"}:
            candidate = path_parts[1]
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
                return candidate

    return None

def normalize_sentiment(text: str) -> str:
    value = (text or "").strip().lower()
    if "positive" in value:
        return "positive"
    if "negative" in value:
        return "negative"
    if "neutral" in value:
        return "neutral"
    return "neutral"

def get_youtube_client(api_key: str):
    if not api_key:
        raise ValueError("Missing YouTube API key.")
    return build("youtube", "v3", developerKey=api_key, cache_discovery=False)

def get_groq_client(api_key: str):
    if not api_key:
        raise ValueError("Missing Groq API key.")
    return Groq(api_key=api_key)

# =========================================================
# API VALIDATION
# =========================================================
@st.cache_data(show_spinner=False, ttl=600)
def validate_youtube_key(api_key: str):
    if not api_key:
        return False, "Missing"
    try:
        youtube = get_youtube_client(api_key)
        youtube.videos().list(part="id", id="dQw4w9WgXcQ").execute()
        return True, "Valid"
    except Exception:
        return False, "Invalid"

@st.cache_data(show_spinner=False, ttl=600)
def validate_groq_key(api_key: str):
    if not api_key:
        return False, "Missing"
    try:
        client = get_groq_client(api_key)
        client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=[{"role": "user", "content": "Reply with: ok"}],
            temperature=0,
        )
        return True, "Valid"
    except Exception:
        return False, "Invalid"

# =========================================================
# DATA FETCH
# =========================================================
@st.cache_data(show_spinner=False, ttl=600)
def get_video_details(video_id: str, api_key: str):
    youtube = get_youtube_client(api_key)
    response = youtube.videos().list(
        part="snippet,statistics",
        id=video_id
    ).execute()

    items = response.get("items", [])
    if not items:
        raise ValueError("Video not found, private, or unavailable.")

    item = items[0]
    snippet = item.get("snippet", {})
    stats = item.get("statistics", {})
    thumbs = snippet.get("thumbnails", {})

    thumb = (
        thumbs.get("maxres", {}).get("url")
        or thumbs.get("standard", {}).get("url")
        or thumbs.get("high", {}).get("url")
        or thumbs.get("medium", {}).get("url")
        or thumbs.get("default", {}).get("url")
    )

    return {
        "title": snippet.get("title", "N/A"),
        "channel": snippet.get("channelTitle", "N/A"),
        "published": snippet.get("publishedAt", "N/A"),
        "thumbnail": thumb,
        "description": snippet.get("description", ""),
        "tags": snippet.get("tags", []),
        "views": int(stats.get("viewCount", 0) or 0),
        "likes": int(stats.get("likeCount", 0) or 0),
        "comments": int(stats.get("commentCount", 0) or 0),
    }

@st.cache_data(show_spinner=False, ttl=600)
def get_comments(video_id: str, max_comments: int, api_key: str, order="relevance"):
    youtube = get_youtube_client(api_key)

    rows = []
    request = youtube.commentThreads().list(
        part="snippet",
        videoId=video_id,
        maxResults=min(100, max_comments),
        textFormat="plainText",
        order=order
    )

    while request and len(rows) < max_comments:
        response = request.execute()

        for item in response.get("items", []):
            top = item["snippet"]["topLevelComment"]["snippet"]
            rows.append({
                "comment": clean_text(top.get("textDisplay", "")),
                "author": top.get("authorDisplayName", "Unknown"),
                "comment_like_count": int(top.get("likeCount", 0) or 0),
                "published_at": top.get("publishedAt", "")
            })

            if len(rows) >= max_comments:
                break

        request = youtube.commentThreads().list_next(request, response)

    return pd.DataFrame(rows)

# =========================================================
# GROQ ANALYSIS
# =========================================================
def analyze_comments(df_comments, groq_client, progress_bar=None, status_box=None):
    results = []
    total = len(df_comments)

    for idx, row in df_comments.iterrows():
        comment = row["comment"]

        if status_box is not None:
            status_box.info(f"Analyzing comment {idx + 1} of {total}")

        try:
            response = groq_client.chat.completions.create(
                model="openai/gpt-oss-120b",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a strict JSON classifier for YouTube comments. "
                            "Return only JSON with this schema: "
                            '{"sentiment":"positive|neutral|negative","toxicity":true|false,'
                            '"spam":true|false,"intent":"praise|complaint|question|feedback|other",'
                            '"reason":"short reason"}'
                        ),
                    },
                    {"role": "user", "content": comment}
                ],
                temperature=0,
            )

            raw = response.choices[0].message.content.strip()
            match = re.search(r"\{.*\}", raw, re.DOTALL)

            if match:
                parsed = json.loads(match.group())
            else:
                parsed = {
                    "sentiment": "neutral",
                    "toxicity": False,
                    "spam": False,
                    "intent": "other",
                    "reason": "Unable to parse model response"
                }

            results.append({
                "comment": comment,
                "author": row.get("author", ""),
                "comment_like_count": row.get("comment_like_count", 0),
                "published_at": row.get("published_at", ""),
                "sentiment": normalize_sentiment(parsed.get("sentiment", "neutral")),
                "toxicity": bool(parsed.get("toxicity", False)),
                "spam": bool(parsed.get("spam", False)),
                "intent": parsed.get("intent", "other"),
                "reason": parsed.get("reason", "")
            })

        except Exception as e:
            results.append({
                "comment": comment,
                "author": row.get("author", ""),
                "comment_like_count": row.get("comment_like_count", 0),
                "published_at": row.get("published_at", ""),
                "sentiment": "neutral",
                "toxicity": False,
                "spam": False,
                "intent": "other",
                "reason": f"Fallback: {str(e)[:80]}"
            })

        if progress_bar is not None:
            progress_bar.progress((idx + 1) / total)

    return pd.DataFrame(results)

# =========================================================
# INSIGHTS
# =========================================================
def calculate_video_metrics(video):
    published_raw = video.get("published", "")
    days_live = 1
    try:
        published = datetime.fromisoformat(published_raw.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        days_live = max((now - published).days, 1)
    except Exception:
        pass

    views = video.get("views", 0)
    likes = video.get("likes", 0)
    comments = video.get("comments", 0)

    return {
        "days_live": days_live,
        "views_per_day": round(safe_div(views, days_live), 2),
        "likes_per_day": round(safe_div(likes, days_live), 2),
        "comments_per_day": round(safe_div(comments, days_live), 2),
        "engagement_rate": round((safe_div(likes + comments, views)) * 100, 2),
        "like_to_view_rate": round((safe_div(likes, views)) * 100, 2),
        "comment_to_view_rate": round((safe_div(comments, views)) * 100, 2),
    }

def build_summary(df, video_metrics):
    if df.empty:
        return {
            "positive_pct": 0.0,
            "neutral_pct": 0.0,
            "negative_pct": 0.0,
            "toxic_pct": 0.0,
            "spam_pct": 0.0,
            "question_pct": 0.0,
            "praise_pct": 0.0,
            "complaint_pct": 0.0,
            "avg_comment_likes": 0.0,
            "audience_health": "Unknown"
        }

    positive_pct = round((df["sentiment"] == "positive").mean() * 100, 1)
    neutral_pct = round((df["sentiment"] == "neutral").mean() * 100, 1)
    negative_pct = round((df["sentiment"] == "negative").mean() * 100, 1)
    toxic_pct = round(df["toxicity"].mean() * 100, 1)
    spam_pct = round(df["spam"].mean() * 100, 1)
    question_pct = round((df["intent"] == "question").mean() * 100, 1)
    praise_pct = round((df["intent"] == "praise").mean() * 100, 1)
    complaint_pct = round((df["intent"] == "complaint").mean() * 100, 1)
    avg_comment_likes = round(df["comment_like_count"].mean(), 2)

    score = (
        positive_pct * 0.45
        + video_metrics["engagement_rate"] * 5
        - negative_pct * 0.35
        - toxic_pct * 0.5
        - spam_pct * 0.3
    )

    if score >= 40:
        audience_health = "Excellent"
    elif score >= 25:
        audience_health = "Good"
    elif score >= 14:
        audience_health = "Moderate"
    else:
        audience_health = "Needs Attention"

    return {
        "positive_pct": positive_pct,
        "neutral_pct": neutral_pct,
        "negative_pct": negative_pct,
        "toxic_pct": toxic_pct,
        "spam_pct": spam_pct,
        "question_pct": question_pct,
        "praise_pct": praise_pct,
        "complaint_pct": complaint_pct,
        "avg_comment_likes": avg_comment_likes,
        "audience_health": audience_health
    }

def generate_recommendations(summary, video_metrics):
    recs = []

    if summary["negative_pct"] >= 30:
        recs.append("Negative sentiment is high. Improve topic clarity, pacing, or expectation-setting in the title and intro.")

    if summary["toxic_pct"] >= 8:
        recs.append("Toxicity is elevated. Add a pinned moderation note and filter abusive language more aggressively.")

    if summary["spam_pct"] >= 5:
        recs.append("Spam-like activity is noticeable. Review suspicious comments regularly and tighten moderation settings.")

    if video_metrics["engagement_rate"] < 2:
        recs.append("Engagement is low. Add a sharper hook in the first 15 seconds and ask one direct question at the end.")

    if summary["question_pct"] >= 20:
        recs.append("Many viewers are asking questions. Add an FAQ in the description or reply to common questions in a follow-up video.")

    if summary["complaint_pct"] > summary["praise_pct"]:
        recs.append("Complaints exceed praise. Review the most-liked negative comments to identify the biggest friction point.")

    if not recs:
        recs.append("Audience response is healthy. Double down on this topic style and replicate the structure in future videos.")

    return recs[:6]

# =========================================================
# CHARTS
# =========================================================
def make_sentiment_chart(df):
    cdf = df["sentiment"].value_counts().rename_axis("Sentiment").reset_index(name="Count")
    if cdf.empty:
        cdf = pd.DataFrame({"Sentiment": ["positive", "neutral", "negative"], "Count": [0, 0, 0]})

    fig = px.bar(
        cdf,
        x="Sentiment",
        y="Count",
        text="Count",
        color="Sentiment",
        template="plotly_dark",
        color_discrete_map={
            "positive": "#20c997",
            "neutral": "#4dabf7",
            "negative": "#ff6b6b"
        },
        title="Sentiment Distribution"
    )
    fig.update_layout(
        height=350,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=10, t=45, b=10)
    )
    fig.update_traces(marker_line_width=0, textposition="outside")
    return fig

def make_risk_chart(df):
    toxic = float(df["toxicity"].mean() * 100) if len(df) else 0
    spam = float(df["spam"].mean() * 100) if len(df) else 0
    safe = max(100 - toxic - spam, 0)

    fig = go.Figure(data=[
        go.Pie(
            labels=["Safe", "Toxic", "Spam"],
            values=[safe, toxic, spam],
            hole=0.62,
            marker=dict(colors=["#20c997", "#ff6b6b", "#f59f00"]),
            textinfo="label+percent"
        )
    ])
    fig.update_layout(
        title="Conversation Risk Mix",
        template="plotly_dark",
        height=350,
        showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=10, t=45, b=10)
    )
    return fig

def make_intent_chart(df):
    idf = df["intent"].value_counts().rename_axis("Intent").reset_index(name="Count")
    if idf.empty:
        idf = pd.DataFrame({"Intent": ["other"], "Count": [0]})

    fig = px.bar(
        idf,
        x="Intent",
        y="Count",
        text="Count",
        template="plotly_dark",
        color="Intent",
        title="Comment Intent Breakdown"
    )
    fig.update_layout(
        height=350,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=10, r=10, t=45, b=10),
        showlegend=False
    )
    fig.update_traces(textposition="outside")
    return fig

# =========================================================
# UI COMPONENTS
# =========================================================
def show_kpi(label, value, sub=""):
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True
    )

def show_comments(df, title):
    st.markdown(f'<div class="section-title">{title}</div>', unsafe_allow_html=True)
    if df.empty:
        st.markdown('<div class="glass-card">No comments available.</div>', unsafe_allow_html=True)
        return

    for _, row in df.iterrows():
        st.markdown(
            f"""
            <div class="comment-box">
                <div class="small-muted">{row.get("author","Unknown")} • Likes: {row.get("comment_like_count",0)} • {row.get("intent","other")}</div>
                <div style="margin-top:6px;">{row.get("comment","")}</div>
                <div class="small-muted" style="margin-top:8px;">{row.get("reason","")}</div>
            </div>
            """,
            unsafe_allow_html=True
        )

# =========================================================
# HEADER
# =========================================================
st.markdown("""
<div class="hero-card">
    <div style="font-size:2rem;font-weight:800;color:white;">🎬 YouTube AI Analyzer Pro</div>
    <div class="small-muted" style="margin-top:6px;">
        Analyze YouTube video metadata and public comments for sentiment, toxicity, spam risk, intent, and actionable improvement suggestions.
    </div>
</div>
""", unsafe_allow_html=True)

# =========================================================
# API STATUS ONLY
# =========================================================
yt_ok, yt_msg = validate_youtube_key(YOUTUBE_API_KEY)
groq_ok, groq_msg = validate_groq_key(GROQ_API_KEY)

c1, c2 = st.columns(2)
with c1:
    if yt_ok:
        st.success("YouTube API Key: Valid")
    else:
        st.error(f"YouTube API Key: {yt_msg}")

with c2:
    if groq_ok:
        st.success("Groq API Key: Valid")
    else:
        st.error(f"Groq API Key: {groq_msg}")

# =========================================================
# INPUTS
# =========================================================
col_a, col_b = st.columns([3, 1])
with col_a:
    url = st.text_input("Enter YouTube URL", placeholder="Paste YouTube video URL here")
with col_b:
    comment_order = st.selectbox("Comment Order", ["relevance", "time"])

col_c, col_d = st.columns([1.5, 1.5])
with col_c:
    max_comments = st.slider("Comments to analyze", 10, 200, 50)
with col_d:
    analyze_clicked = st.button("Analyze", use_container_width=True)

# =========================================================
# ANALYSIS
# =========================================================
if analyze_clicked:
    try:
        if not yt_ok:
            st.error("YouTube API key is not valid. Please fix the .env value and rerun.")
            st.stop()

        if not groq_ok:
            st.error("Groq API key is not valid. Please fix the .env value and rerun.")
            st.stop()

        video_id = extract_video_id(url)
        if not video_id:
            st.error("Invalid YouTube URL")
            st.stop()

        groq_client = get_groq_client(GROQ_API_KEY)

        progress = st.progress(0)
        status = st.empty()

        with st.spinner("Fetching video details..."):
            status.info("Loading video details...")
            video = get_video_details(video_id, YOUTUBE_API_KEY)
            progress.progress(0.15)

        with st.spinner("Fetching comments..."):
            status.info("Loading comments...")
            comments_df = get_comments(video_id, max_comments, YOUTUBE_API_KEY, order=comment_order)
            progress.progress(0.35)

        if comments_df.empty:
            st.warning("No public comments found or comments are disabled for this video.")
            st.stop()

        with st.spinner("Analyzing comments with AI..."):
            analyzed_df = analyze_comments(comments_df, groq_client, progress, status)

        status.success("Analysis complete")
        progress.progress(1.0)

        video_metrics = calculate_video_metrics(video)
        summary = build_summary(analyzed_df, video_metrics)
        recommendations = generate_recommendations(summary, video_metrics)

        # -------------------------------------------------
        # VIDEO OVERVIEW
        # -------------------------------------------------
        st.markdown('<div class="section-title">Video Overview</div>', unsafe_allow_html=True)
        v1, v2 = st.columns([1, 2])

        with v1:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            if video["thumbnail"]:
                st.image(video["thumbnail"], use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)

        with v2:
            tags_html = "".join([f'<span class="pill">{t}</span>' for t in video.get("tags", [])[:8]]) or '<span class="pill">No tags</span>'
            st.markdown(
                f"""
                <div class="glass-card">
                    <div style="font-size:1.35rem;font-weight:800;color:white;">{video["title"]}</div>
                    <div class="small-muted" style="margin-top:6px;">Channel: {video["channel"]}</div>
                    <div class="small-muted">Published: {video["published"]}</div>
                    <div class="small-muted" style="margin-top:8px;">{video["description"][:280] + ("..." if len(video["description"]) > 280 else "")}</div>
                    <div style="margin-top:12px;">{tags_html}</div>
                </div>
                """,
                unsafe_allow_html=True
            )

        # -------------------------------------------------
        # KPI ROW 1
        # -------------------------------------------------
        st.markdown('<div class="section-title">Core Performance</div>', unsafe_allow_html=True)
        k1, k2, k3, k4 = st.columns(4)
        with k1:
            show_kpi("Views", format_int(video["views"]), "Total public views")
        with k2:
            show_kpi("Likes", format_int(video["likes"]), "Total public likes")
        with k3:
            show_kpi("Comments", format_int(video["comments"]), "Video comment count")
        with k4:
            show_kpi("Audience Health", summary["audience_health"], "Overall response quality")

        # -------------------------------------------------
        # KPI ROW 2
        # -------------------------------------------------
        st.markdown('<div class="section-title">Insight Metrics</div>', unsafe_allow_html=True)
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            show_kpi("Engagement Rate", f"{video_metrics['engagement_rate']}%", "Likes + comments vs views")
        with m2:
            show_kpi("Views / Day", format_int(round(video_metrics["views_per_day"])), f"{video_metrics['days_live']} days live")
        with m3:
            show_kpi("Positive Sentiment", f"{summary['positive_pct']}%", "Share of positive comments")
        with m4:
            show_kpi("Risk Comments", f"{summary['toxic_pct'] + summary['spam_pct']:.1f}%", "Toxic + spam combined")

        # -------------------------------------------------
        # KPI ROW 3
        # -------------------------------------------------
        st.markdown('<div class="section-title">Deep Audience Signals</div>', unsafe_allow_html=True)
        d1, d2, d3, d4 = st.columns(4)
        with d1:
            show_kpi("Questions", f"{summary['question_pct']}%", "Curiosity / confusion level")
        with d2:
            show_kpi("Praise", f"{summary['praise_pct']}%", "Positive appreciation")
        with d3:
            show_kpi("Complaints", f"{summary['complaint_pct']}%", "Feedback or dissatisfaction")
        with d4:
            show_kpi("Avg Comment Likes", summary["avg_comment_likes"], "Average engagement per comment")

        # -------------------------------------------------
        # CHARTS
        # -------------------------------------------------
        st.markdown('<div class="section-title">Visual Insights</div>', unsafe_allow_html=True)
        ch1, ch2, ch3 = st.columns(3)

        with ch1:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.plotly_chart(make_sentiment_chart(analyzed_df), use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)

        with ch2:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.plotly_chart(make_risk_chart(analyzed_df), use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)

        with ch3:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            st.plotly_chart(make_intent_chart(analyzed_df), use_container_width=True)
            st.markdown('</div>', unsafe_allow_html=True)

        # -------------------------------------------------
        # RECOMMENDATIONS
        # -------------------------------------------------
        st.markdown('<div class="section-title">Recommendations</div>', unsafe_allow_html=True)
        st.markdown('<div class="glass-card">', unsafe_allow_html=True)
        for rec in recommendations:
            st.markdown(f"- {rec}")
        st.markdown('</div>', unsafe_allow_html=True)

        # -------------------------------------------------
        # COMMENT PANELS
        # -------------------------------------------------
        top_positive = analyzed_df[analyzed_df["sentiment"] == "positive"].sort_values("comment_like_count", ascending=False).head(5)
        top_negative = analyzed_df[analyzed_df["sentiment"] == "negative"].sort_values("comment_like_count", ascending=False).head(5)

        colp, coln = st.columns(2)
        with colp:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            show_comments(top_positive, "Top Positive Comments")
            st.markdown('</div>', unsafe_allow_html=True)

        with coln:
            st.markdown('<div class="glass-card">', unsafe_allow_html=True)
            show_comments(top_negative, "Top Negative Comments")
            st.markdown('</div>', unsafe_allow_html=True)

        # -------------------------------------------------
        # FULL TABLE
        # -------------------------------------------------
        st.markdown('<div class="section-title">Detailed Comment Table</div>', unsafe_allow_html=True)
        st.dataframe(analyzed_df, use_container_width=True, height=420)

        # -------------------------------------------------
        # DOWNLOADS
        # -------------------------------------------------
        csv_bytes = analyzed_df.to_csv(index=False).encode("utf-8")
        summary_json = json.dumps(
            {
                "video": video,
                "video_metrics": video_metrics,
                "summary": summary,
                "recommendations": recommendations
            },
            ensure_ascii=False,
            indent=2
        ).encode("utf-8")

        dl1, dl2 = st.columns(2)
        with dl1:
            st.download_button(
                "Download CSV",
                data=csv_bytes,
                file_name="youtube_analysis.csv",
                mime="text/csv",
                use_container_width=True
            )
        with dl2:
            st.download_button(
                "Download Summary JSON",
                data=summary_json,
                file_name="youtube_summary.json",
                mime="application/json",
                use_container_width=True
            )

    except HttpError as e:
        st.error(f"YouTube API error: {e}")
    except Exception as e:
        msg = str(e)
        if "invalid_api_key" in msg.lower() or "401" in msg.lower():
            st.error("One of the API keys is invalid. Update the .env file and rerun.")
        else:
            st.error(msg)
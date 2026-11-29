"""収集先の一覧。足したい・外したいときはここだけ直せばよい。

weight: 公式発表ほど高く（同じ話題なら一次情報を優先させるため）
lang:   en / ja
"""

SOURCES = [
    # --- 各社の公式発表（一次情報） ---
    {"name": "OpenAI", "url": "https://openai.com/news/rss.xml", "weight": 3.0, "lang": "en"},
    {"name": "Google AI Blog", "url": "https://blog.google/technology/ai/rss/", "weight": 3.0, "lang": "en"},
    {"name": "Google DeepMind", "url": "https://deepmind.google/blog/rss.xml", "weight": 3.0, "lang": "en"},
    {"name": "Microsoft AI Blog", "url": "https://blogs.microsoft.com/ai/feed/", "weight": 2.5, "lang": "en"},
    {"name": "NVIDIA Blog", "url": "https://blogs.nvidia.com/feed/", "weight": 2.0, "lang": "en"},
    {"name": "Hugging Face Blog", "url": "https://huggingface.co/blog/feed.xml", "weight": 2.0, "lang": "en"},
    # Anthropic・Meta は公式RSSがないため、ニュース検索で拾う
    {"name": "Google News (Anthropic/Claude)",
     "url": "https://news.google.com/rss/search?q=Anthropic+Claude+when:4d&hl=en-US&gl=US&ceid=US:en",
     "weight": 2.0, "lang": "en"},
    {"name": "Google News (Meta AI)",
     "url": "https://news.google.com/rss/search?q=%22Meta+AI%22+OR+Llama+when:4d&hl=en-US&gl=US&ceid=US:en",
     "weight": 1.5, "lang": "en"},
    # --- 海外の報道 ---
    {"name": "TechCrunch AI", "url": "https://techcrunch.com/category/artificial-intelligence/feed/", "weight": 1.5, "lang": "en"},
    {"name": "The Verge AI", "url": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml", "weight": 1.5, "lang": "en"},
    {"name": "Ars Technica AI", "url": "https://arstechnica.com/ai/feed/", "weight": 1.5, "lang": "en"},
    {"name": "VentureBeat AI", "url": "https://venturebeat.com/category/ai/feed/", "weight": 1.2, "lang": "en"},
    {"name": "MIT Technology Review AI", "url": "https://www.technologyreview.com/topic/artificial-intelligence/feed", "weight": 1.5, "lang": "en"},
    {"name": "Hacker News (AI, 100pt+)",
     "url": "https://hnrss.org/newest?q=AI+OR+LLM+OR+OpenAI+OR+Anthropic+OR+Gemini&points=100",
     "weight": 1.0, "lang": "en"},
    # --- 国内の報道 ---
    {"name": "ITmedia AI+", "url": "https://rss.itmedia.co.jp/rss/2.0/aiplus.xml", "weight": 1.5, "lang": "ja"},
    {"name": "Publickey", "url": "https://www.publickey1.jp/atom.xml", "weight": 1.0, "lang": "ja"},
    {"name": "Google News (生成AI)",
     "url": "https://news.google.com/rss/search?q=%E7%94%9F%E6%88%90AI+when:4d&hl=ja&gl=JP&ceid=JP:ja",
     "weight": 1.0, "lang": "ja"},
]

# 見出しにこれらが入っていたら加点（AI業界全般の大きな話題を拾いやすくする）
BOOST_KEYWORDS = [
    "launch", "release", "introduc", "announce", "model", "GPT", "Claude", "Gemini",
    "Llama", "agent", "open-source", "open source", "regulation", "EU AI Act", "funding",
    "acquir", "chip", "GPU", "発表", "公開", "提供開始", "新モデル", "規制", "買収", "資金調達",
]

# 収集の対象にする時間の幅（時間）。配信は水・土の週2回なので、
# 前回の配信からの間（土→水は4日、水→土は3日）に少し重ねる。
WINDOW_HOURS_BY_WEEKDAY = {2: 100, 5: 76}  # 日本時間の曜日（月=0）。水=2, 土=5
WINDOW_HOURS_DEFAULT = 100
# 1つの収集先から候補に残す最大件数
PER_SOURCE_CAP = 8
# Geminiに渡す候補の最大件数
MAX_CANDIDATES = 60

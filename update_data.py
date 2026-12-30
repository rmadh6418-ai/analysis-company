import requests
import json
import time
import re
from concurrent.futures import ThreadPoolExecutor

# [새로 추가된 라이브러리들] 주식수와 유동비율 처리를 위해 필요합니다.
from datetime import datetime, timedelta
try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python 3.8 이하 호환
    ZoneInfo = None
import pandas as pd
from bs4 import BeautifulSoup
import math  # 🌟 볼린저밴드 연산용 추가
import os
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
import matplotlib as mpl
import platform

# 🌟 [추가] 차트 한글 폰트 깨짐 방지 설정
if platform.system() == 'Windows':
    mpl.rcParams['font.family'] = 'Malgun Gothic'
elif platform.system() == 'Darwin': # Mac
    mpl.rcParams['font.family'] = 'AppleGothic'
else: # Linux (GitHub Actions 환경)
    mpl.rcParams['font.family'] = 'NanumGothic'
mpl.rcParams['axes.unicode_minus'] = False
import threading
CHART_LOCK = threading.Lock()

# 👇 바로 아래에 추가
THREAD_LOCAL = threading.local()

def get_thread_session():
    if not hasattr(THREAD_LOCAL, "session"):
        s = requests.Session()
        s.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Referer": "https://finance.naver.com/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7"
        })
        THREAD_LOCAL.session = s
    return THREAD_LOCAL.session
    
PREV_QUANT_DATA = {}

def get_cached_free_float(ticker, max_age_days=7):
    prev = PREV_QUANT_DATA.get(ticker)
    if not isinstance(prev, dict) or prev.get("freeFloatStatus") != "OK":
        return None

    rate_str = str(prev.get("freeFloatRate", "")).replace("%", "").strip()
    updated_at_str = prev.get("freeFloatUpdatedAt")
    if not rate_str or rate_str == "-" or not updated_at_str:
        return None

    try:
        rate_val = float(rate_str)
        if not (0 < rate_val <= 100):
            return None
        updated_dt = datetime.fromisoformat(str(updated_at_str))
        if updated_dt.tzinfo is not None:
            updated_dt = updated_dt.replace(tzinfo=None)
        if timedelta(days=-1) <= (datetime.now() - updated_dt) <= timedelta(days=max_age_days):
            return prev
    except Exception:
        return None
    return None

# ================= KOSPI 200 전체 종목 분류 ================= #
KOSPI200_SECTORS = {
    "반도체·IT·장비": {"삼성전자": "005930", "SK하이닉스": "000660", "삼성전기": "009150", "LG이노텍": "011070", "LG전자": "066570", "LG디스플레이": "034220", "한미반도체": "042700", "DB하이텍": "000990", "이수페타시스": "007660", "해성디에스": "195870", "LX세미콘": "108320", "한솔케미칼": "014680", "삼화콘덴서": "001820", "케이씨": "029460", "케이씨텍": "281820"},
    "이차전지·소재": {"LG에너지솔루션": "373220", "POSCO홀딩스": "005490", "삼성SDI": "006400", "포스코퓨처엠": "003670", "에코프로머티": "450080", "엘앤에프": "066970", "코스모신소재": "005070", "코스모화학": "005420", "솔루스첨단소재": "336370", "금양": "001570", "더블유씨피": "393890", "롯데에너지머티리얼즈": "020150", "SK아이이테크놀로지": "361610"},
    "플랫폼·게임·소프트웨어": {"NAVER": "035420", "카카오": "035720", "크래프톤": "259960", "엔씨소프트": "036570", "넷마블": "251270", "카카오페이": "377300", "카카오뱅크": "323410", "삼성에스디에스": "018260", "현대오토에버": "307950", "롯데이노베이트": "286940", "포스코DX": "022100", "다우기술": "023590", "에스원": "012750", "NHN": "181710", "더블유게임즈": "192080"},
    "엔터·미디어·통신": {"SK텔레콤": "017670", "KT": "030200", "LG유플러스": "032640", "제일기획": "030000", "이노션": "214320", "CJ ENM": "035760", "스튜디오드래곤": "253450"},
    "자동차·부품·타이어": {"현대차": "005380", "기아": "000270", "현대모비스": "012330", "현대글로비스": "086280", "현대위아": "011210", "HL만도": "204320", "에스엘": "005850", "한국타이어앤테크놀로지": "161390", "금호타이어": "073240", "넥센타이어": "002350", "화신": "010690", "성우하이텍": "015750", "명신산업": "009900", "DN오토모티브": "007340"},
    "조선·기계·운송": {"HD한국조선해양": "009540", "HD현대중공업": "329180", "삼성중공업": "010140", "한화오션": "042660", "한화엔진": "082740", "HD현대마린엔진": "071970", "HD현대마린솔루션": "443060", "HMM": "011200", "대한항공": "003490", "아시아나항공": "020560", "팬오션": "028670", "CJ대한통운": "000120", "두산밥캣": "241560", "HD현대건설기계": "267270", "한국카본": "017960", "현대엘리베이": "017800", "두산로보틱스": "454910", "SK오션플랜트": "100090", "경동나비엔": "009450", "세진중공업": "075580", "대한조선": "439260", "한화머시너리앤서비스홀딩스": "0220W0"},
    "방위산업·우주항공": {"한화에어로스페이스": "012450", "현대로템": "064350", "한국항공우주": "047810", "LIG넥스원": "079550", "한화시스템": "272210", "풍산": "103140"},
    "원전·전력설비": {"가온전선": "000500", "산일전기": "062040", "두산에너빌리티": "034020", "한국전력": "015760", "한전기술": "052690", "한전KPS": "051600", "LS ELECTRIC": "010120", "HD현대일렉트릭": "267260", "효성중공업": "298040", "대한전선": "001440", "일진전기": "103590", "두산퓨얼셀": "336260", "씨에스윈드": "112610", "LS에코에너지": "229640", "대원전선": "006340", "대원전선우": "006345", "지역난방공사": "071320"},
    "제약·바이오": {"삼성에피스홀딩스": "0126Z0", "삼성바이오로직스": "207940", "셀트리온": "068270", "유한양행": "000100", "한미약품": "128940", "SK바이오팜": "326030", "SK바이오사이언스": "302440", "녹십자": "006280", "종근당": "185750", "대웅제약": "069620", "대원제약": "003220", "보령": "003850", "JW중외제약": "001060", "영진약품": "003520", "일동제약": "249420", "환인제약": "016580", "한올바이오파마": "009420", "신풍제약": "019170", "에스디바이오센서": "137310", "대웅": "003090", "바이오노트": "377740"},
    "화학·정유·에너지": {"LG화학": "051910", "SK이노베이션": "096770", "S-Oil": "010950", "한화솔루션": "009830", "롯데케미칼": "011170", "금호석유": "011780", "SKC": "011790", "효성첨단소재": "298050", "효성티앤씨": "298020", "OCI홀딩스": "010060", "대한유화": "006650", "한국가스공사": "036460", "SK가스": "018670", "롯데정밀화학": "004000", "애경케미칼": "161000", "태광산업": "003240", "후성": "093370", "케이카": "381970", "TKG휴켐스": "069260", "이수스페셜티케미컬": "457190", "PI첨단소재": "178920", "SK케미칼": "285130", "OCI": "456040", "한국쉘석유": "002960", "율촌화학": "008730", "SK케미칼우": "28513K"},
    "철강·비철금속·소재": {"고려아연": "010130", "현대제철": "004020", "동국제강": "460860", "세아제강": "306200", "세아베스틸지주": "001430", "KG모빌리티": "003620", "영풍": "000670", "동원산업": "006040", "포스코인터내셔널": "047050", "세아제강지주": "003030", "삼아알미늄": "006110"},
    "금융·지주사": {"KB금융": "105560", "신한지주": "055550", "하나금융지주": "086790", "우리금융지주": "316140", "메리츠금융지주": "138040", "기업은행": "024110", "BNK금융지주": "138930", "DGB금융지주": "139130", "JB금융지주": "175330", "SK": "034730", "LG": "003550", "HD현대": "267250", "CJ": "001040", "LS": "006260", "한화": "000880", "GS": "078930", "삼성물산": "028260", "두산": "000150", "효성": "004800", "BGF": "027410", "롯데지주": "004990", "롯데지주우": "00499K", "현대지에프홀딩스": "005440", "케이뱅크": "279570"},
    "증권·보험": {"삼성생명": "032830", "삼성화재": "000810", "DB손해보험": "005830", "현대해상": "001450", "한화생명": "088350", "한화손해보험": "000370", "롯데손해보험": "000400", "코리안리": "003690", "미래에셋증권": "006800", "한국금융지주": "071050", "NH투자증권": "005940", "삼성증권": "016360", "키움증권": "039490", "대신증권": "003540", "한화투자증권": "003530", "신영증권": "001720", "유안타증권": "003470", "유안타증권우": "003475", "서울보증보험": "031210"},
    "건설·건자재": {"현대건설": "000720", "GS건설": "006360", "대우건설": "047040", "DL이앤씨": "375500", "HDC현대산업개발": "294870", "삼성E&A": "028050", "KCC": "002380", "아세아시멘트": "183190", "한일시멘트": "300720", "동서": "026960", "아세아": "002030"},
    "미용의료·화장품·소비재": {"아모레퍼시픽": "090430", "LG생활건강": "051900", "한국콜마": "161890", "코스맥스": "192820", "아모레G": "002790", "애경산업": "018250", "F&F": "383220", "영원무역": "111110", "한섬": "020000", "휠라홀딩스": "081660", "코웨이": "021240", "쿠쿠홈시스": "284740", "에이피알": "278470", "영원무역홀딩스": "009970", "신세계인터내셔날": "031430"},
    "음식료·유통": {"KT&G": "033780", "CJ제일제당": "097950", "삼양식품": "003230", "오리온": "271560", "농심": "004370", "롯데웰푸드": "280360", "하이트진로": "000080", "대상": "001680", "오뚜기": "007310", "롯데칠성": "005300", "이마트": "139480", "BGF리테일": "282330", "GS리테일": "007070", "신세계": "004170", "롯데쇼핑": "023530", "현대백화점": "069960", "호텔신라": "008770", "강원랜드": "035250", "GKL": "114090", "빙그레": "005180", "현대그린푸드": "453340", "SK네트웍스": "001740", "롯데칠성우": "005305"}
}

# ================= KOSDAQ 150 전체 종목 분류 ================= #
KOSDAQ150_SECTORS = {
    "반도체·IT·장비": {"씨엠티엑스": "388210", "리노공업": "058470", "HPSP": "403870", "이오테크닉스": "039030", "주성엔지니어링": "036930", "솔브레인": "357780", "동진쎄미켐": "005290", "하나머티리얼즈": "166090", "원익IPS": "240810", "테크윙": "089030", "ISC": "095340", "심텍": "222800", "대덕전자": "353200", "파크시스템스": "140860", "티씨케이": "064760", "원익QnC": "074600", "두산테스나": "131970", "유진테크": "084370", "SFA반도체": "036540", "네오셈": "253590", "덕산네오룩스": "213420", "피에스케이": "031980", "고영": "098460", "제주반도체": "080220", "테스": "095610", "원익홀딩스": "030530", "에스티아이": "039440", "아이쓰리시스템": "214430", "하나마이크론": "067310", "에스앤에스텍": "101490", "티에스이": "131290", "코미코": "183300", "와이씨": "232140", "퀄리타스반도체": "432720", "어보브반도체": "102120", "가온칩스": "399720", "오픈엣지테크놀로지": "394280", "에이직랜드": "445090", "텔레칩스": "054450", "넥스틴": "348210", "파두": "440110", "에스에이엠티": "031330", "GST": "083450", "브이엠": "089970", "이엔에프테크놀로지": "102710", "필옵틱스": "161580", "제이앤티씨": "204270", "샘씨엔에스": "252990", "티엘비": "356860", "기가비스": "420770"},
    "이차전지·소재": {"에코프로비엠": "247540", "에코프로": "086520", "대주전자재료": "078600", "엔켐": "348370", "나노신소재": "121600", "피엔티": "137400", "동화기업": "025900", "성일하이텍": "365340", "더블유씨피": "393890", "윤성에프앤씨": "372170", "천보": "278280", "에코프로에이치엔": "383310", "새빗켐": "107600", "씨아이에스": "222080", "신성델타테크": "065350", "레이크머티리얼즈": "281740", "포스코엠텍": "009520", "이녹스첨단소재": "272290", "탑머티리얼": "360070", "제이오": "418550", "신성에스티": "416180"},
    "제약·바이오": {"알테오젠": "196170", "HLB": "028300", "삼천당제약": "000250", "리가켐바이오": "141080", "에스티팜": "237690", "휴젤": "145020", "클래시스": "214150", "파마리서치": "214450", "셀트리온제약": "068760", "케어젠": "214370", "에이비엘바이오": "298380", "메디톡스": "086900", "오스코텍": "039200", "펩트론": "087010", "차바이오텍": "085660", "보로노이": "310210", "HK이노엔": "195940", "네이처셀": "007390", "올릭스": "226950", "엘앤씨바이오": "290650", "씨젠": "096530", "동국제약": "086450", "디앤디파마텍": "347850", "제넥신": "095700", "현대바이오": "048410", "젬백스": "082270", "루닛": "328130", "뷰노": "338220", "제이엘케이": "322510", "코어라인소프트": "384470", "큐로셀": "372320", "신테카바이오": "226330", "툴젠": "199800", "바이오다인": "314930", "큐리언트": "115180", "제이에스링크": "127120", "앱클론": "174900", "지아이이노베이션": "358570", "로킷헬스케어": "376900", "에이프릴바이오": "397030", "지투지바이오": "456160", "씨어스": "458870", "알지노믹스": "476830", "리브스메드": "491000", "에임드바이오": "0009K0"},
    "플랫폼·게임·소프트웨어": {"펄어비스": "263750", "카카오게임즈": "293490", "위메이드": "112040", "넥슨게임즈": "225570", "컴투스": "078340", "네오위즈": "095660", "웹젠": "069080", "안랩": "053800", "위메이드맥스": "101730", "데브시스터즈": "194480", "한글과컴퓨터": "030520", "다우데이타": "032190", "엠게임": "058630", "아이티센": "124500", "코나아이": "052400", "NHN한국사이버결제": "060250", "엠로": "058970", "마음AI": "377220", "솔트룩스": "304100", "크라우드웍스": "355390", "폴라리스오피스": "041020", "이스트소프트": "047560"},
    "엔터·미디어·통신": {"JYP Ent.": "035900", "에스엠": "041510", "와이지엔터테인먼트": "122870", "SOOP": "067160", "하이브": "352820", "디어유": "376300", "초록뱀미디어": "047820", "삼화네트웍스": "046390", "카페24": "042000"},
    "미용의료·화장품·소비재": {"실리콘투": "257720", "원텍": "336570", "브이티": "018290", "마녀공장": "439090", "코스메카코리아": "241710", "펌텍코리아": "251970", "감성코퍼레이션": "036620", "메가스터디교육": "215200", "아난티": "025980", "제이투케이바이오": "420570", "씨앤씨인터내셔널": "352480"},
    "로봇·기계·부품": {"레인보우로보틱스": "277810", "에스에프에이": "056190", "로보티즈": "108490", "에스피지": "058610", "휴림로봇": "090710", "로보스타": "090360", "티로보틱스": "117730", "유일로보틱스": "388720", "에브리봇": "270660", "유진로봇": "056080", "알에스오토메이션": "140670", "하이젠알앤엠": "160190", "삼현": "437730", "성광벤드": "014620", "태광": "023160", "서진시스템": "178320", "비에이치아이": "083650", "엔젤로보틱스": "455900", "뉴로메카": "348340", "에스비비테크": "389500", "큐렉소": "060280", "클로봇": "466100"},
    "기타·통신장비": {"케이엠더블유": "032500", "쏠리드": "050890", "인텔리안테크": "189300", "RFHIC": "218410", "쎄트렉아이": "099320", "제룡전기": "033100", "LS마린솔루션": "060370", "동성화인텍": "033500", "시노펙스": "025320", "우리기술투자": "041190", "미래에셋벤처투자": "100790", "서부T&D": "006730", "삼표시멘트": "038500", "하림지주": "003380", "에코아이": "448280", "대한광통신": "010170", "아주IB투자": "027360", "이녹스": "088390", "스피어": "347700"}
}

TARGET_STOCKS = {}
for sector, companies in KOSPI200_SECTORS.items(): TARGET_STOCKS.update(companies)
for sector, companies in KOSDAQ150_SECTORS.items(): TARGET_STOCKS.update(companies)

# KRX(pykrx)는 사용하지 않습니다. 총발행주식수는 네이버 종목 API에서 우선 수집하고,
# 해당 값이 없을 때만 시가총액/현재가로 보조 계산합니다.


# ================= 유동주식비율 전용 파서 ================= #
def parse_free_float_data(html):
    """WiseReport/FnGuide 회사현황 HTML에서 유동주식비율을 라벨 기준으로 추출한다.

    반환값: (비율(float) 또는 None, 유동주식수(int) 또는 None)
    주의: 페이지 안의 아무 퍼센트나 가져오지 않고, 반드시 유동비율 라벨에
          붙어 있는 값만 읽는다.
    """
    if not html:
        return None, None

    soup = BeautifulSoup(html, "html.parser")
    labels = (
        "유동주식수/비율",
        "유동주식수 / 비율",
        "발행주식수/유동비율",
        "발행주식수 / 유동비율",
        "유동주식비율",
        "유동비율",
    )

    def clean_number(text):
        text = str(text).replace(",", "").replace("주", "").replace("%", "").strip()
        try:
            return float(text)
        except (TypeError, ValueError):
            return None

    def parse_value(value_text, label):
        value_text = " ".join(str(value_text).split())
        if not value_text:
            return None, None

        # '유동주식수/비율'은 '유동주식수 / 유동비율' 두 값이 함께 있는 경우가 많다.
        if "유동주식수" in label and "/" in value_text:
            pair = re.search(
                r"(?P<shares>[\d,]+)\s*주?\s*/\s*(?P<rate>\d{1,3}(?:\.\d+)?)\s*%?",
                value_text,
            )
            if pair:
                shares = int(pair.group("shares").replace(",", ""))
                rate = clean_number(pair.group("rate"))
                if shares > 0 and rate is not None and 0 < rate <= 100:
                    return rate, shares

        # 비율 라벨 뒤의 값 구간만 사용한다. 슬래시가 있으면 마지막 항목이 비율이다.
        ratio_text = value_text.rsplit("/", 1)[-1] if "/" in value_text else value_text
        match = re.search(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%?", ratio_text)
        if match:
            rate = clean_number(match.group(1))
            if rate is not None and 0 < rate <= 100:
                return rate, None
        return None, None

    # 1) 표 행 단위로 라벨 셀과 그 오른쪽 값 셀만 연결한다.
    for tr in soup.find_all("tr"):
        cells = tr.find_all(["th", "td"], recursive=False)
        cell_texts = [" ".join(cell.stripped_strings) for cell in cells]
        row_text = " ".join(cell_texts)

        selected_label = next((label for label in labels if label in row_text), None)
        if not selected_label:
            continue

        label_index = next(
            (i for i, value in enumerate(cell_texts) if selected_label in value),
            None,
        )
        if label_index is not None and label_index + 1 < len(cell_texts):
            value_text = " ".join(cell_texts[label_index + 1:])
        else:
            # label과 값이 같은 셀/텍스트 노드에 들어 있는 구조 대응
            pos = row_text.find(selected_label)
            value_text = row_text[pos + len(selected_label):] if pos >= 0 else ""

        rate, float_shares = parse_value(value_text, selected_label)
        if rate is not None:
            return rate, float_shares

    # 2) 표가 아닌 레이아웃 대응. label 이후 120자만 확인한다.
    plain = " ".join(soup.get_text(" ", strip=True).split())
    for label in labels:
        for match in re.finditer(re.escape(label), plain):
            value_text = plain[match.end():match.end() + 120]
            rate, float_shares = parse_value(value_text, label)
            if rate is not None:
                return rate, float_shares

    return None, None


def fetch_free_float_from_wisereport(session, ticker):
    """WiseReport/FnGuide 회사현황 페이지에서 실제 유동주식비율을 가져온다.

    네이버 구형 finance.naver.com URL은 현재 새 stock.naver.com 화면으로
    리다이렉트될 수 있어 유동비율 수집원으로 사용하지 않는다.
    """
    urls = [
        f"https://navercomp2.wisereport.co.kr/v2/company/c1010001.aspx?cmp_cd={ticker}",
        f"https://comp.wisereport.co.kr/wisefn/company/c1010001.aspx?cmp_cd={ticker}&cn=",
    ]
    last_error = None

    for url in urls:
        try:
            response = session.get(url, timeout=12, allow_redirects=True)
            response.raise_for_status()
            rate, floating_shares = parse_free_float_data(response.text)
            if rate is not None:
                source = "WiseReport company overview"
                return rate, floating_shares, source, response.url
        except Exception as exc:
            last_error = exc

    if last_error:
        return None, None, f"REQUEST_ERROR: {last_error.__class__.__name__}", None
    return None, None, "LABEL_NOT_FOUND", None

# ================= 최신 일봉 데이터 수집기 ================= #
def _kst_now():
    """실행 서버의 시간대와 무관하게 한국 시간 기준 현재 시각을 반환한다."""
    if ZoneInfo is not None:
        return datetime.now(ZoneInfo("Asia/Seoul"))
    return datetime.utcnow() + timedelta(hours=9)


def _to_float(value, default=None):
    try:
        if value is None or value == "":
            return default
        return float(str(value).replace(",", "").replace("+", "").strip())
    except (TypeError, ValueError):
        return default


def _normalize_yyyymmdd(value):
    """네이버 날짜 필드를 YYYYMMDD 형식으로 통일한다."""
    if value is None:
        return ""
    value = str(value).strip()
    digits = re.sub(r"[^0-9]", "", value)
    return digits[:8] if len(digits) >= 8 else ""


def fetch_daily_chart_data(session, ticker, basic_data=None):
    """네이버 최신 일봉 API(/day)로 250봉을 우선 수집하고, 200봉 미만이거나 당일 봉이 빠졌으면 fchart와 실시간 시세로 보정한다.

    반환: dates, opens, highs, lows, closes, volumes, source
    dates는 YYYYMMDD이며 모든 배열은 오래된 날짜부터 최신 날짜 순서다.
    """
    now_kst = _kst_now()
    today = now_kst.strftime("%Y%m%d")
    tomorrow = (now_kst + timedelta(days=1)).strftime("%Y%m%d")
    start_date = (now_kst - timedelta(days=420)).strftime("%Y%m%d")
    by_date = {}
    source = ""

    def _append_items(items):
        added = 0
        for item in items if isinstance(items, list) else []:
            date = _normalize_yyyymmdd(
                item.get("localDate") or item.get("localTradedAt") or item.get("date")
            )
            o = _to_float(item.get("openPrice"))
            h = _to_float(item.get("highPrice"))
            l = _to_float(item.get("lowPrice"))
            c = _to_float(item.get("closePrice"))
            v = _to_float(item.get("accumulatedTradingVolume") or item.get("volume"), 0)
            if date and all(val is not None and val > 0 for val in (o, h, l, c)):
                if date not in by_date:
                    added += 1
                by_date[date] = (date, o, h, l, c, v or 0)
        return added

    # 1) 최신 네이버 기간 지정 일봉 API (/day + YYYYMMDD0000 12자리 형식)
    try:
        url = (
            f"https://api.stock.naver.com/chart/domestic/item/{ticker}/day"
            f"?startDateTime={start_date}0000&endDateTime={tomorrow}0000"
        )
        response = session.get(url, timeout=10)
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, list):
            price_infos = payload
        elif isinstance(payload, dict):
            price_infos = payload.get("priceInfos", payload.get("items", []))
        else:
            price_infos = []
        _append_items(price_infos)
        if by_date:
            source = "NAVER_CHART_DAY_API"
    except Exception as exc:
        print(f"[{ticker}] 최신 일봉(/day) API 실패: {exc}")

    # 2) 모바일 가격 이력 API 백업 (1단계 실패 시 - 200일선 확보를 위해 최대 5페이지 조회)
    if len(by_date) < 200:
        try:
            before_cnt = len(by_date)
            for page in range(1, 6):
                url = f"https://m.stock.naver.com/api/stock/{ticker}/price?pageSize=60&page={page}"
                response = session.get(url, timeout=10)
                response.raise_for_status()
                payload = response.json()
                if isinstance(payload, dict):
                    payload = payload.get("priceInfos", payload.get("items", []))
                if not isinstance(payload, list) or not payload:
                    break
                _append_items(payload)
                if len(by_date) >= 250:
                    break
            if len(by_date) > before_cnt:
                source = f"{source}+NAVER_PRICE_API" if source else "NAVER_PRICE_API"
        except Exception as exc:
            print(f"[{ticker}] 모바일 가격 이력 API 실패: {exc}")

    # 3) fchart XML 보완: 200봉 미만이거나(과거봉 보충) 평일 장중 오늘 캔들이 빠졌을 때 실행
    is_market_day_time = (now_kst.weekday() < 5 and now_kst.hour >= 9)
    need_fchart = (len(by_date) < 200) or (is_market_day_time and max(by_date) < today)
    if need_fchart:
        try:
            is_full_fallback = (len(by_date) == 0)
            latest_existing = max(by_date) if by_date else ""
            url = (
                f"https://fchart.stock.naver.com/sise.nhn?symbol={ticker}"
                f"&timeframe=day&count=250&requestType=0&_={int(time.time() * 1000)}"
            )
            response = session.get(url, timeout=10)
            response.raise_for_status()
            added_today = False
            added_past = False
            for data_str in re.findall(r'<item\s+data="([^"]+)"', response.text):
                parts = data_str.split("|")
                if len(parts) < 6:
                    continue
                date = _normalize_yyyymmdd(parts[0])
                o, h, l, c, v = [_to_float(x) for x in parts[1:6]]
                if not date or not all(val is not None and val > 0 for val in (o, h, l, c)):
                    continue
                if is_full_fallback:
                    by_date[date] = (date, o, h, l, c, v or 0)
                elif date not in by_date:
                    by_date[date] = (date, o, h, l, c, v or 0)
                    if latest_existing and date > latest_existing:
                        added_today = True
                    else:
                        added_past = True
            if is_full_fallback and by_date:
                source = "NAVER_FCHART_FALLBACK"
            else:
                if added_past:
                    source += "+FCHART_PAST"
                if added_today:
                    source += "+FCHART_TODAY"
        except Exception as exc:
            print(f"[{ticker}] fchart 보완 실패: {exc}")

    # 4) 장중 및 장마감 후 실시간 시세로 당일 봉 최종 보정 (신형 UTF-8 API 우선 + 구형 백업)
    realtime_applied = False
    basic_trade_date = _normalize_yyyymmdd((basic_data or {}).get("localTradedAt"))

    # 4-1) 네이버 신형 실시간 API (UTF-8 JSON, 거래일시 직접 포함)
    try:
        new_rt_url = f"https://polling.finance.naver.com/api/realtime/domestic/stock/{ticker}"
        new_rt_res = session.get(new_rt_url, timeout=5)
        new_rt_res.raise_for_status()
        new_rt_json = new_rt_res.json()
        datas = new_rt_json.get("datas", [])
        rt_data = datas[0] if datas else {}

        rt_trade_date = _normalize_yyyymmdd(rt_data.get("localTradedAt"))
        market_status = str(rt_data.get("marketStatus", "")).upper()
        is_trading_today = (market_status == "OPEN") or (rt_trade_date == today) or (basic_trade_date == today)

        if is_trading_today:
            rt_close = _to_float(rt_data.get("closePrice"))
            rt_open = _to_float(rt_data.get("openPrice"))
            rt_high = _to_float(rt_data.get("highPrice"))
            rt_low = _to_float(rt_data.get("lowPrice"))
            rt_volume = _to_float(rt_data.get("accumulatedTradingVolume"), 0)

            if all(val is not None and val > 0 for val in (rt_open, rt_high, rt_low, rt_close)):
                by_date[today] = (today, rt_open, rt_high, rt_low, rt_close, rt_volume or 0)
                source += "+REALTIME_V2" if source else "REALTIME_V2"
                realtime_applied = True
    except Exception as exc:
        print(f"[{ticker}] 신형 실시간 일봉 보정 생략: {exc}")

    # 4-2) 구형 polling API 백업 (4-1 실패 시에만 실행)
    if not realtime_applied:
        try:
            realtime_url = (
                "https://polling.finance.naver.com/api/realtime"
                f"?query=SERVICE_ITEM:{ticker}"
            )
            rt_res = session.get(realtime_url, timeout=5)
            rt_res.raise_for_status()

            try:
                rt_text = rt_res.content.decode("utf-8")
            except UnicodeDecodeError:
                rt_text = rt_res.content.decode("cp949", errors="ignore")
            rt_json = json.loads(rt_text)

            areas = rt_json.get("result", {}).get("areas", [])
            rt_data = areas[0].get("datas", [])[0] if areas and areas[0].get("datas") else {}
            market_status = str(rt_data.get("ms", rt_data.get("marketStatus", ""))).upper()
            is_trading_today = (market_status == "OPEN") or (basic_trade_date == today)

            if is_trading_today:
                rt_close = _to_float(rt_data.get("nv", rt_data.get("closePrice")))
                rt_open = _to_float(rt_data.get("ov", rt_data.get("openPrice")))
                rt_high = _to_float(rt_data.get("hv", rt_data.get("highPrice")))
                rt_low = _to_float(rt_data.get("lv", rt_data.get("lowPrice")))
                rt_volume = _to_float(rt_data.get("aq", rt_data.get("accumulatedTradingVolume")), 0)

                if all(val is not None and val > 0 for val in (rt_open, rt_high, rt_low, rt_close)):
                    by_date[today] = (today, rt_open, rt_high, rt_low, rt_close, rt_volume or 0)
                    source += "+REALTIME" if source else "REALTIME"
        except Exception as exc:
            print(f"[{ticker}] 실시간 일봉 보정 생략: {exc}")

    if not by_date:
        raise RuntimeError(f"{ticker}: 네이버 일봉 데이터를 가져오지 못했습니다.")

    # 날짜순 정렬 후 최신 250개 봉 사용 (120·200일 이동평균선 계산용)
    rows = [by_date[d] for d in sorted(by_date)][-250:]
    dates = [r[0] for r in rows]
    opens = [r[1] for r in rows]
    highs = [r[2] for r in rows]
    lows = [r[3] for r in rows]
    closes = [r[4] for r in rows]
    volumes = [r[5] for r in rows]
    return dates, opens, highs, lows, closes, volumes, source

# ================= AI 10대 패턴 자동 작도 차트 생성기 (돌파완료 / 돌파임박 구분 버전) ================= #
def generate_pattern_chart(ticker, closes, opens, highs, lows, peaks, troughs, primary_pattern, status_tag="돌파완료", dates=None):
    os.makedirs("charts", exist_ok=True)
    save_path = f"charts/{ticker}.png"
    
    n = min(60, len(closes))
    c_arr, o_arr, h_arr, l_arr = closes[-n:], opens[-n:], highs[-n:], lows[-n:]
    offset = len(closes) - n

    fig = Figure(figsize=(10, 5.2), dpi=150)
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    
    fig.patch.set_facecolor('#ffffff')
    ax.set_facecolor('#ffffff')

    # 1. 한국형 캔들 차트 (양봉: 빨강, 음봉: 파랑)
    price_range = max(h_arr) - min(l_arr)
    min_body = price_range * 0.008 if price_range > 0 else 1

    for i in range(n):
        color = '#ef4444' if c_arr[i] >= o_arr[i] else '#2563eb'
        ax.plot([i, i], [l_arr[i], h_arr[i]], color=color, linewidth=1.4, zorder=3)
        bottom = min(o_arr[i], c_arr[i])
        height = max(abs(c_arr[i] - o_arr[i]), min_body)
        ax.bar(i, height, bottom=bottom, width=0.62, color=color, edgecolor=color, zorder=4)

    # 2. 이평선 (20일선, 60일선)
    # 주의: 과거 구간의 이동평균 데이터가 부족할 때 sum(빈 리스트)=0이
    # 차트에 0원으로 그려지지 않도록 None으로 공백 처리한다.
    ma20_list = [None] * n
    ma60_list = [None] * n
    for i in range(n):
        end_idx = offset + i + 1  # 원본 종가 배열 기준, 현재 봉 다음 위치
        if end_idx >= 20:
            ma20_list[i] = sum(closes[end_idx - 20:end_idx]) / 20
        if end_idx >= 60:
            ma60_list[i] = sum(closes[end_idx - 60:end_idx]) / 60

    if any(v is not None for v in ma20_list):
        ax.plot(range(n), ma20_list, color='#f59e0b', linewidth=1.3, alpha=0.85, label='MA20', zorder=2)
    if any(v is not None for v in ma60_list):
        ax.plot(range(n), ma60_list, color='#10b981', linewidth=1.3, alpha=0.85, label='MA60', zorder=2)

    local_peaks = [(idx - offset, val) for idx, val in peaks if idx >= offset]
    local_troughs = [(idx - offset, val) for idx, val in troughs if idx >= offset]

    eng_labels = {
        "역헤드앤숄더": "Inverse Head & Shoulders",
        "삼중 바닥": "Triple Bottom",
        "컵앤핸들": "Cup & Handle",
        "원형 바닥": "Rounding Bottom",
        "상승 삼각수렴": "Ascending Triangle",
        "상승 박스권": "Box Range Breakout",
        "하락 쐐기형": "Falling Wedge",
        "불 플래그": "Bull Flag",
        "불 페넌트": "Bull Pennant",
        "V자형 반등": "V-Shape Rebound"
    }
    chart_title = eng_labels.get(primary_pattern, "AI Pattern")
    is_confirmed = (status_tag == "돌파완료")
    is_early = (status_tag == "초기포착")
    
    if is_confirmed: state_en = "BREAKOUT (돌파)"
    elif is_early: state_en = "EARLY CATCH (선취매)"
    else: state_en = "IMMINENT (임박)"

    # 3. 대표 패턴 1개 정밀 작도
    if primary_pattern in ["역헤드앤숄더", "삼중 바닥"] and len(local_troughs) >= 3:
        t_pts = local_troughs[-3:]
        ax.plot([p[0] for p in t_pts], [p[1] for p in t_pts], color='#2563eb', linestyle='--', linewidth=2.5, marker='o', markersize=7, label='Bottom Support', zorder=6)
        if len(local_peaks) >= 2:
            neck_y = max(local_peaks[-2][1], local_peaks[-1][1])
            start_x = local_peaks[-2][0]
            ax.plot([start_x, n-1], [neck_y, neck_y], color='#dc2626', linewidth=2.6, label='Neckline (Target)', zorder=6)

    elif primary_pattern in ["상승 삼각수렴", "상승 박스권"] and len(local_peaks) >= 2 and len(local_troughs) >= 2:
        p1, p2 = local_peaks[-2], local_peaks[-1]
        tr1, tr2 = local_troughs[-2], local_troughs[-1]
        res_y = max(p1[1], p2[1])
        ax.plot([p1[0], n-1], [res_y, res_y], color='#dc2626', linewidth=2.6, label='Resistance Line', zorder=6)
        slope_tr = (tr2[1] - tr1[1]) / max(1, (tr2[0] - tr1[0]))
        end_tr_y = tr2[1] + slope_tr * ((n - 1) - tr2[0])
        ax.plot([tr1[0], n-1], [tr1[1], end_tr_y], color='#2563eb', linewidth=2.5, label='Support Trend', zorder=6)

    elif primary_pattern == "하락 쐐기형" and len(local_peaks) >= 2 and len(local_troughs) >= 2:
        p1, p2 = local_peaks[-2], local_peaks[-1]
        tr1, tr2 = local_troughs[-2], local_troughs[-1]
        slope_p = (p2[1] - p1[1]) / max(1, (p2[0] - p1[0]))
        end_p_y = p2[1] + slope_p * ((n - 1) - p2[0])
        ax.plot([p1[0], n-1], [p1[1], end_p_y], color='#dc2626', linewidth=2.6, label='Upper Wedge', zorder=6)
        slope_tr = (tr2[1] - tr1[1]) / max(1, (tr2[0] - tr1[0]))
        end_tr_y = tr2[1] + slope_tr * ((n - 1) - tr2[0])
        ax.plot([tr1[0], n-1], [tr1[1], end_tr_y], color='#2563eb', linewidth=2.5, label='Lower Wedge', zorder=6)

    elif primary_pattern in ["컵앤핸들", "원형 바닥"]:
        min_val = min(c_arr)
        min_idx = c_arr.index(min_val)
        end_cup_idx = n - 6 if primary_pattern == "컵앤핸들" else n - 1
        u_x = [0, min_idx, end_cup_idx]
        u_y = [c_arr[0], min_val, c_arr[end_cup_idx]]
        ax.plot(u_x, u_y, color='#7c3aed', linewidth=2.6, linestyle='--', marker='o', markersize=6, label='U-Base Curve', zorder=6)
        res_y = max(c_arr[0], c_arr[end_cup_idx])
        ax.plot([0, n-1], [res_y, res_y], color='#dc2626', linewidth=2.2, linestyle='-', label='Breakout Rim', zorder=6)

    elif primary_pattern in ["불 플래그", "불 페넌트"]:
        pole_start_idx = n - 18
        pole_top_idx = n - 6
        pole_top_val = max(c_arr[-15:-4])
        ax.plot([pole_start_idx, pole_top_idx], [min(c_arr[-20:-10]), pole_top_val], color='#dc2626', linewidth=3.2, label='Flagpole', zorder=6)
        ax.plot([pole_top_idx, n-1], [max(h_arr[-6:]), max(h_arr[-3:])], color='#2563eb', linewidth=2.2, linestyle='--', label='Flag Channel', zorder=6)
        ax.plot([pole_top_idx, n-1], [min(l_arr[-6:]), min(l_arr[-3:])], color='#2563eb', linewidth=2.2, linestyle='--', zorder=6)

    elif primary_pattern == "V자형 반등":
        rec_15 = c_arr[-15:]
        m_v = min(rec_15)
        m_i = (n - 15) + rec_15.index(m_v)
        ax.plot([n-15, m_i, n-1], [c_arr[-15], m_v, c_arr[-1]], color='#dc2626', linewidth=2.8, marker='o', markersize=7, label='V-Rebound Path', zorder=6)

    # 현재 종가 포인트 (돌파: 빨강 / 임박: 주황 / 초기: 찐녹색)
    if is_confirmed: dot_color = '#dc2626'
    elif is_early: dot_color = '#059669' 
    else: dot_color = '#d97706'
    ax.scatter([n-1], [c_arr[-1]], color=dot_color, s=75, zorder=7)

    ax.grid(True, linestyle=':', alpha=0.45, color='#cbd5e1')
    # 우측에 익절·매수·손절 글자 박스가 들어갈 전용 여백 확보 (가격 눈금과 겹침 방지)
    right_pad = max(6, int(n * 0.36))
    ax.set_xlim(-1, n + right_pad)

    # 최신 60개 봉의 날짜를 x축에 표시해 작도 기준일이 하루 밀리는지 확인 가능하게 한다.
    if dates and len(dates) >= n:
        date_slice = dates[-n:]
        tick_positions = sorted(set([0, max(0, n // 5), max(0, 2 * n // 5), max(0, 3 * n // 5), max(0, 4 * n // 5), n - 1]))
        ax.set_xticks(tick_positions)
        ax.set_xticklabels([f"{date_slice[i][4:6]}/{date_slice[i][6:8]}" for i in tick_positions], rotation=0)
    ax.yaxis.tick_right()
    ax.tick_params(axis='both', labelsize=11, colors='#1e293b')
    ax.spines['top'].set_visible(False)
    ax.spines['left'].set_visible(False)

    # 좌측 상단 배지 (초기포착은 에메랄드/녹색 톤 추가)
    if is_confirmed:
        badge_fg, badge_bg, badge_ec = '#be123c', '#fff1f2', '#fecdd3'
    elif is_early:
        badge_fg, badge_bg, badge_ec = '#047857', '#ecfdf5', '#a7f3d0'
    else:
        badge_fg, badge_bg, badge_ec = '#b45309', '#fef3c7', '#fcd34d'
    latest_date_label = dates[-1] if dates else "날짜 미확인"
    ax.text(0.02, 0.93, f"[{ticker}] {chart_title} ({state_en}) | 기준일 {latest_date_label}", transform=ax.transAxes,
            fontsize=12.5, fontweight='bold', color=badge_fg,
            bbox=dict(boxstyle='round,pad=0.35', facecolor=badge_bg, edgecolor=badge_ec))

    # =========================================================================
    # 🌟 [초반 탑승(선취매) 버전] 공격적 타점 및 타이트한 손절 로직 (글자 확대 + 겹침 방지)
    # =========================================================================
    try:
        current_p = c_arr[-1]
        recent_high = max(h_arr[-20:])
        ma5_p = sum(c_arr[-5:]) / 5 if len(c_arr) >= 5 else current_p
        ma20_p = ma20_list[-1] if ('ma20_list' in locals() and ma20_list[-1] is not None) else current_p
        ma60_p = ma60_list[-1] if ('ma60_list' in locals() and ma60_list[-1] is not None) else current_p

        # 1. 매수 타점 (초반 탑승)
        if current_p > ma5_p:
            buy_price = ma5_p * 0.995
        else:
            buy_price = max(ma20_p, min(l_arr[-3:]))

        # 2. 익절 타점 (2분할 유지)
        profit_1 = recent_high
        if recent_high < current_p * 1.05:
            profit_2 = current_p * 1.15
        else:
            profit_2 = recent_high * 1.10

        # 3. 손절 타점
        loss_price = max(buy_price * 0.96, ma20_p * 0.98)
        if loss_price >= buy_price:
            loss_price = buy_price * 0.96

        # 4개 타점 정보 묶기
        targets = [
            {"y": profit_2,  "label": f"2차익절 {int(profit_2):,}원",     "color": "#db2777", "ls": "--"},
            {"y": profit_1,  "label": f"1차익절 {int(profit_1):,}원",     "color": "#9333ea", "ls": "--"},
            {"y": buy_price, "label": f"매수(초반) {int(buy_price):,}원", "color": "#ea580c", "ls": "--"},
            {"y": loss_price,"label": f"손절 {int(loss_price):,}원",      "color": "#2563eb", "ls": ":"},
        ]
        # 낮은 가격부터 정렬해서 박스 겹침 자동 방지
        targets.sort(key=lambda item: item["y"])

        all_low = min(min(l_arr), targets[0]["y"])
        all_high = max(max(h_arr), targets[-1]["y"])
        y_span = max(all_high - all_low, 1)
        min_gap = y_span * 0.11  # 라벨 박스 간 최소 세로 간격

        placed_ys = []
        for item in targets:
            ty = item["y"]
            if placed_ys and (ty - placed_ys[-1]) < min_gap:
                ty = placed_ys[-1] + min_gap
            placed_ys.append(ty)

        # 위·아래 여백 확보 (박스 잘림 방지)
        ax.set_ylim(
            min(all_low, placed_ys[0]) - y_span * 0.08,
            max(all_high, placed_ys[-1]) + y_span * 0.13
        )

        # 가로 점선 + 큼직한 가격 박스 출력
        for item, text_y in zip(targets, placed_ys):
            real_y = item["y"]
            col = item["color"]
            # 점선은 마지막 캔들 끝까지만 깔끔하게 긋기
            ax.plot([-1, n - 0.3], [real_y, real_y], color=col, linestyle=item["ls"], linewidth=1.6, alpha=0.85, zorder=5)
            # 우측 전용 여백에 큼직한 가격 배지 표시 (점선과 연결선 포함)
            ax.annotate(
                item["label"],
                xy=(n - 0.3, real_y),
                xytext=(n + 1.2, text_y),
                color=col,
                fontsize=12,        # 👈 글자 크기 조절 위치 (더 키우고 싶으면 13~14로 변경)
                fontweight='bold',
                va='center',
                ha='left',
                bbox=dict(boxstyle='round,pad=0.3', facecolor='#ffffff', edgecolor=col, linewidth=1.3, alpha=0.95),
                arrowprops=dict(arrowstyle='-', color=col, lw=1.1, alpha=0.85),
                zorder=8
            )
    except Exception as e:
        print(f"[{ticker}] 타점 작도 중 오류: {e}")
    # =========================================================================

    ax.legend(loc='lower left', fontsize=10, framealpha=0.9)

    fig.tight_layout()
    canvas.print_png(save_path)

# ================= 개별 종목 정보 수집 메인 함수 ================= #
def fetch_stock_data(name, ticker):
    # 기술적 지표 저장 공간 확보 (새로 추가된 주식수 필드 포함)
    stock_info = {
        "name": name, "price": "N/A", "targetPrice": "-", "changeRate": "0.00%", "direction": "FLAT", "rawPrice": 0,
        "marketCap": "-", "foreignRate": "-", "per": "-", "fwdPer": "-", "pbr": "-", "dividend": "-",
        "totalShares": 0, "floatingShares": 0, "freeFloatRate": "-",
        "freeFloatSource": None, "freeFloatStatus": "NOT_COLLECTED",
        "freeFloatUpdatedAt": None, "floatingSharesMethod": None, "freeFloatUrl": None,
        "peg": "N/A", "pegDesc": "EPS 부족",
        "chartPattern": "특이 캔들 없음",  # 🌟 캔들 패턴 저장 공간 추가
        "chartDate": "-", "chartSource": "-", "chartToday": False,
        "tech": {"ma5": "-", "ma20": "-", "ma33": "-", "ma60": "-", "ma120": "-", "ma200": "-", "rsi": "-", "macd": "-", "bbUpper": "-", "bbLower": "-"},
        "finance": { "years": [], "revs": [], "ops": [], "opMs": [], "npMs": [], "debts": [], "epss": [] }
    }
    
    session = get_thread_session()
    
    # API 데이터 요청 (에러 방어)
    try: res_basic = session.get(f"https://m.stock.naver.com/api/stock/{ticker}/basic", timeout=5).json()
    except: res_basic = {}
    try: res_integ = session.get(f"https://m.stock.naver.com/api/stock/{ticker}/integration", timeout=5).json()
    except: res_integ = {}
    try: res_fin = session.get(f"https://m.stock.naver.com/api/stock/{ticker}/finance/annual", timeout=5).json()
    except: res_fin = {}

    # 기본 주가 데이터
    try:
        raw_price_str = "".join(filter(str.isdigit, str(res_basic.get("closePrice", "0"))))
        stock_info["rawPrice"] = int(raw_price_str) if raw_price_str else 0
        stock_info["price"] = res_basic.get("closePrice", "N/A")
        
        fluctuation = float(res_basic.get("fluctuationsRatio", 0))
        if fluctuation > 0: stock_info["direction"], stock_info["changeRate"] = "UP", f"▲ +{fluctuation}%"
        elif fluctuation < 0: stock_info["direction"], stock_info["changeRate"] = "DOWN", f"▼ {abs(fluctuation)}%"
    except: pass

    # 차트 데이터: 최신 네이버 일봉 API + 장중 실시간 보정 + 구형 fchart 백업
    try:
        dates, opens, highs, lows, closes, volumes, chart_source = fetch_daily_chart_data(
            session, ticker, res_basic
        )
        stock_info["chartDate"] = dates[-1]
        stock_info["chartSource"] = chart_source
        stock_info["chartToday"] = (dates[-1] == _kst_now().strftime("%Y%m%d"))
        print(f"[{ticker}] 차트 기준일={dates[-1]} / source={chart_source} / bars={len(closes)}")
        
        if len(closes) > 0:
            if len(closes) >= 5: stock_info["tech"]["ma5"] = f"{int(sum(closes[-5:]) / 5):,}"
            
            if len(closes) >= 20: 
                ma20 = sum(closes[-20:]) / 20
                stock_info["tech"]["ma20"] = f"{int(ma20):,}"
                
                # 🌟 볼린저 밴드 (20, 2) 계산
                variance = sum((x - ma20) ** 2 for x in closes[-20:]) / 20
                std_dev = math.sqrt(variance)
                stock_info["tech"]["bbUpper"] = int(ma20 + (std_dev * 2))
                stock_info["tech"]["bbLower"] = int(ma20 - (std_dev * 2))
                
            if len(closes) >= 33: stock_info["tech"]["ma33"] = f"{int(sum(closes[-33:]) / 33):,}"
            if len(closes) >= 60: stock_info["tech"]["ma60"] = f"{int(sum(closes[-60:]) / 60):,}"
            if len(closes) >= 120: stock_info["tech"]["ma120"] = f"{int(sum(closes[-120:]) / 120):,}"
            if len(closes) >= 200: stock_info["tech"]["ma200"] = f"{int(sum(closes[-200:]) / 200):,}"

            if len(closes) >= 15:
                deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
                gains = [d if d > 0 else 0 for d in deltas]
                losses = [-d if d < 0 else 0 for d in deltas]
                
                avg_gain = sum(gains[:14]) / 14
                avg_loss = sum(losses[:14]) / 14
                
                for i in range(14, len(deltas)):
                    avg_gain = (avg_gain * 13 + gains[i]) / 14
                    avg_loss = (avg_loss * 13 + losses[i]) / 14
                    
                if avg_loss == 0: stock_info["tech"]["rsi"] = "100.0"
                else:
                    rs = avg_gain / avg_loss
                    stock_info["tech"]["rsi"] = f"{100 - (100 / (1 + rs)):.1f}"

            if len(closes) >= 26:
                def get_ema(data, period):
                    k = 2 / (period + 1)
                    ema_val = sum(data[:period]) / period
                    for p in data[period:]:
                        ema_val = (p - ema_val) * k + ema_val
                    return ema_val
                    
                ema12 = get_ema(closes, 12)
                ema26 = get_ema(closes, 26)
                macd_val = ema12 - ema26
                stock_info["tech"]["macd"] = f"{macd_val:,.1f}"

            # 🌟 순수 파이썬 캔들 패턴 분석 (라이브러리 불필요, 초고속 연산)
            if len(closes) >= 3:
                pattern_str = ""
                # 최근 3일치 데이터 (o=시가, c=종가, h=고가, l=저가)
                o1, c1, h1, l1 = opens[-1], closes[-1], highs[-1], lows[-1]
                o2, c2, h2, l2 = opens[-2], closes[-2], highs[-2], lows[-2]
                o3, c3, h3, l3 = opens[-3], closes[-3], highs[-3], lows[-3]

                # 1. 도지(십자)형: 몸통이 전체 캔들 길이의 10% 이하일 때
                body1 = abs(c1 - o1)
                range1 = h1 - l1
                if range1 > 0 and (body1 / range1) < 0.1:
                    pattern_str += "도지(십자)형 "

                # 2. 장악형: 전일 몸통을 당일 몸통이 완전히 감쌀 때
                if c2 < o2 and c1 > o1 and c1 > o2 and o1 < c2:
                    pattern_str += "상승장악형 "
                elif c2 > o2 and c1 < o1 and c1 < o2 and o1 > c2:
                    pattern_str += "하락장악형 "

                # 3. 적삼병 / 흑삼병: 3거래일 연속 상승 또는 하락 추세
                if c1 > o1 and c2 > o2 and c3 > o3 and c1 > c2 > c3:
                    pattern_str += "적삼병 "
                elif c1 < o1 and c2 < o2 and c3 < o3 and c1 < c2 < c3:
                    pattern_str += "흑삼병 "

                # 🌟 4. 망치형(Hammer) / 역망치형(Shooting Star)
                body1 = abs(c1 - o1)
                lower_shadow1 = min(o1, c1) - l1
                upper_shadow1 = h1 - max(o1, c1)
                
                if body1 > 0:
                    # 밑꼬리가 몸통의 2배 이상, 윗꼬리는 매우 짧음 (망치형: 바닥권 반등 신호)
                    if lower_shadow1 >= body1 * 2.0 and upper_shadow1 <= body1 * 0.5:
                        pattern_str += "망치형(양봉) " if c1 > o1 else "망치형(음봉) "
                    # 윗꼬리가 몸통의 2배 이상, 밑꼬리는 매우 짧음 (역망치/유성형: 단기 고점 신호)
                    elif upper_shadow1 >= body1 * 2.0 and lower_shadow1 <= body1 * 0.5:
                        pattern_str += "역망치형(양봉) " if c1 > o1 else "유성형(음봉) "
                # =========================================================================
                # 🌟 [정밀 타이트 + 예비돌파 분리 + 초기포착] 10대 상승 패턴 검증 알고리즘
                # =========================================================================
                if len(closes) >= 60 and len(volumes) >= 22:
                    try:
                        # 0. 공통 검증 변수
                        avg_vol_20 = sum(volumes[-22:-2]) / 20 if sum(volumes[-22:-2]) > 0 else 1
                        recent_vol = max(volumes[-2:])
                        vol_ratio = recent_vol / avg_vol_20
                        
                        body1 = abs(c1 - o1)
                        upper_shadow1 = h1 - max(o1, c1)
                        is_valid_candle = ((c1 >= o1) or (c1 >= closes[-2])) and (upper_shadow1 <= max(body1, c1 * 0.01) * 1.3)
                        is_imminent_candle = (c1 >= o1 * 0.99) and (upper_shadow1 <= max(body1, c1 * 0.01) * 1.2)
                        
                        ma5_val = sum(closes[-5:]) / 5
                        ma20_val = sum(closes[-20:]) / 20
                        
                        span_a = ((max(highs[-9:]) + min(lows[-9:])) / 2 + (max(highs[-26:]) + min(lows[-26:])) / 2) / 2
                        span_b = (max(highs[-52:]) + min(lows[-52:])) / 2
                        cloud_top = max(span_a, span_b)

                        # 🌟 돌파완료 / 돌파임박 / "초기포착" 판별 헬퍼 함수
                        def eval_breakout_state(res_price, brk_min, brk_max, min_vol, imm_min, current_support=None):
                            if res_price <= 0: return ""
                            if res_price * brk_min <= c1 <= res_price * brk_max and is_valid_candle and vol_ratio >= min_vol:
                                return "돌파완료"
                            if res_price * imm_min <= c1 < res_price * brk_min and c1 > ma5_val and c1 > ma20_val and is_imminent_candle:
                                return "돌파임박"
                            if current_support and (current_support * 0.98 <= c1 <= current_support * 1.04) and c1 >= o1:
                                return "초기포착"
                            return ""

                        def find_pivots(prices, window=3):
                            pks, trs = [], []
                            for i in range(window, len(prices) - window):
                                is_pk, is_tr = True, True
                                for j in range(1, window + 1):
                                    if prices[i] < prices[i-j] or prices[i] < prices[i+j]: is_pk = False
                                    if prices[i] > prices[i-j] or prices[i] > prices[i+j]: is_tr = False
                                if is_pk:
                                    if not pks or (i - pks[-1][0] >= window): pks.append((i, prices[i]))
                                    elif prices[i] > pks[-1][1]: pks[-1] = (i, prices[i])
                                if is_tr:
                                    if not trs or (i - trs[-1][0] >= window): trs.append((i, prices[i]))
                                    elif prices[i] < trs[-1][1]: trs[-1] = (i, prices[i])
                            return pks, trs

                        peaks, troughs = find_pivots(closes, 3)
                        offset_60 = len(closes) - 60
                        rp = [p for p in peaks if p[0] >= offset_60]
                        rt = [t for t in troughs if t[0] >= offset_60]

                        macro_pattern, macro_state = "", ""
                        if len(rt) >= 3 and len(rp) >= 2:
                            t1, t2, t3 = rt[-3][1], rt[-2][1], rt[-1][1]
                            neckline = max(rp[-2][1], rp[-1][1])
                            if t2 < t1 and t2 < t3 and abs(t1 - t3) / t1 < 0.05:
                                st = eval_breakout_state(neckline, 0.985, 1.07, 1.2, 0.96, current_support=t3)
                                if st: macro_pattern, macro_state = "역헤드앤숄더", st
                            elif abs(t1 - t2)/t1 < 0.035 and abs(t2 - t3)/t2 < 0.035 and t3 >= min(t1, t2) * 0.98:
                                st = eval_breakout_state(neckline, 0.985, 1.07, 1.15, 0.96, current_support=t3)
                                if st: macro_pattern, macro_state = "삼중 바닥", st

                        if not macro_pattern and len(rp) >= 2 and len(rt) >= 2:
                            cup_left_high = max(closes[-60:-15])
                            cup_bottom = min(closes[-45:-6])
                            cup_depth = cup_left_high - cup_bottom
                            handle_low = min(lows[-6:])
                            handle_drop = cup_left_high - handle_low
                            if cup_depth >= cup_left_high * 0.08 and 0 < handle_drop <= (cup_depth * 0.45):
                                st = eval_breakout_state(cup_left_high, 0.98, 1.06, 1.15, 0.955, current_support=handle_low)
                                if st: macro_pattern, macro_state = "컵앤핸들", st

                        if not macro_pattern:
                            min_60 = min(closes[-60:])
                            min_60_idx = closes[-60:].index(min_60)
                            neckline_round = max(closes[-60:-42])
                            if 15 <= min_60_idx <= 45 and c1 > ma20_val:
                                st = eval_breakout_state(neckline_round, 0.985, 1.06, 1.15, 0.96, current_support=min_60)
                                if st: macro_pattern, macro_state = "원형 바닥", st

                        micro_pattern, micro_state = "", ""
                        if len(rp) >= 2 and len(rt) >= 2:
                            p1, p2 = rp[-2][1], rp[-1][1]
                            tr1, tr2 = rt[-2][1], rt[-1][1]
                            box_top = max(p1, p2)
                            if abs(p1 - p2)/p1 < 0.025 and tr2 > tr1 * 1.015:
                                st = eval_breakout_state(box_top, 0.985, 1.06, 1.15, 0.96, current_support=tr2)
                                if st: micro_pattern, micro_state = "상승 삼각수렴", st
                            elif abs(p1 - p2)/p1 < 0.025 and abs(tr1 - tr2)/tr1 < 0.03:
                                st = eval_breakout_state(box_top, 0.99, 1.06, 1.2, 0.96, current_support=tr2)
                                if st: micro_pattern, micro_state = "상승 박스권", st
                            elif p2 < p1 * 0.985 and tr2 < tr1 * 0.99 and (p1 - p2) > (tr1 - tr2) * 1.1:
                                st = eval_breakout_state(p2, 0.99, 1.06, 1.1, 0.965, current_support=tr2)
                                if st: micro_pattern, micro_state = "하락 쐐기형", st

                        if not micro_pattern and len(closes) >= 20:
                            pole_start = min(closes[-20:-10])
                            pole_top = max(closes[-15:-4])
                            pole_height = pole_top - pole_start
                            flag_low = min(lows[-5:])
                            if pole_height >= pole_start * 0.12 and 0 < (pole_top - flag_low) <= (pole_height * 0.45):
                                sub_name = "불 페넌트" if (highs[-2] <= highs[-5] * 1.015 and lows[-2] >= lows[-5] * 0.985) else "불 플래그"
                                if pole_top * 0.98 <= c1 <= pole_top * 1.06 and is_valid_candle:
                                    micro_pattern, micro_state = sub_name, "돌파완료"
                                elif pole_top * 0.955 <= c1 < pole_top * 0.98 and c1 > ma5_val and c1 > ma20_val and is_imminent_candle:
                                    micro_pattern, micro_state = sub_name, "돌파임박"
                                elif (flag_low * 0.98 <= c1 <= flag_low * 1.04) and c1 >= o1:
                                    micro_pattern, micro_state = sub_name, "초기포착"

                        if not micro_pattern:
                            recent_15 = closes[-15:]
                            recent_min_idx = recent_15.index(min(recent_15))
                            if 2 <= recent_min_idx <= 12:
                                max_before = max(recent_15[:recent_min_idx])
                                if max_before > 0 and recent_15[recent_min_idx] > 0:
                                    fall_rate = (max_before - recent_15[recent_min_idx]) / max_before
                                    rise_rate = (c1 - recent_15[recent_min_idx]) / recent_15[recent_min_idx]
                                    if fall_rate >= 0.09 and rise_rate >= 0.07:
                                        if c1 > ma5_val and c1 > ma20_val and is_valid_candle and vol_ratio >= 1.2:
                                            micro_pattern, micro_state = "V자형 반등", "돌파완료"

                        candidates = []
                        if macro_pattern: candidates.append((macro_pattern, macro_state))
                        if micro_pattern: candidates.append((micro_pattern, micro_state))

                        # 🌟 [복구 핵심] 기본 캔들 패턴(적삼병 등)과 10대 패턴을 안전하게 병합
                        final_pattern = pattern_str 
                        if candidates:
                            overall_state = "돌파완료" if any(st == "돌파완료" for _, st in candidates) else ("초기포착" if any(st == "초기포착" for _, st in candidates) else "돌파임박")
                            pattern_names = " ".join([p for p, _ in candidates])
                            final_pattern += f" {overall_state} {pattern_names}"
                            if c1 > cloud_top: final_pattern += " 구름대돌파"
                            
                            stock_info["chartPattern"] = final_pattern.strip()
                            stock_info["hasPatternChart"] = True
                            
                            # 🌟 [복구 핵심] 패턴 차트 이미지 생성 함수 재호출!
                            confirmed_list = [p for p, st in candidates if st == overall_state]
                            primary_p = confirmed_list[0] if confirmed_list else candidates[0][0]
                            with CHART_LOCK:
                                generate_pattern_chart(ticker, closes, opens, highs, lows, peaks, troughs, primary_p, overall_state, dates=dates)
                        else:
                            # 10대 패턴이 없어도 기본 캔들 패턴은 UI로 전송
                            stock_info["chartPattern"] = final_pattern.strip() if final_pattern.strip() else "특이 캔들 없음"

                    except Exception as loop_e:
                        print(f"[{ticker}] 패턴 연산 에러: {loop_e}")
                else:
                    # 상장된 지 60일이 안 된 신규 상장주 등의 경우 기본 캔들 패턴만 전송
                    stock_info["chartPattern"] = pattern_str.strip() if pattern_str.strip() else "특이 캔들 없음"
                # =========================================================================
                    
                    # 🌟 10대 패턴이 포함된 경우에만 작도 차트 이미지 생성
                    target_10 = ["역헤드앤숄더", "컵앤핸들", "상승 삼각수렴", "불 플래그", "하락 쐐기형",
                                 "삼중 바닥", "원형 바닥", "불 페넌트", "상승 박스권", "V자형 반등"]
                    if any(p in pattern_str for p in target_10):
                        stock_info["hasPatternChart"] = True
                        generate_pattern_chart(ticker, closes, opens, highs, lows, peaks, troughs, pattern_str, dates=dates)
    except Exception as e: 
        print(f"[{ticker}] 기술적 지표 연산 중 오류 발생: {e}")

    # 목표주가 및 지표 1차 추출 (모바일 API)
    try:
        if res_basic.get("cnsTargetPrice"):
            digits = "".join(filter(str.isdigit, str(res_basic["cnsTargetPrice"])))
            if digits and int(digits) > 0: stock_info["targetPrice"] = f"{int(digits):,}"
            
        opinion = res_integ.get("opinion")
        if isinstance(opinion, dict) and stock_info["targetPrice"] == "-":
            tp_val = str(opinion.get("targetPrice", ""))
            digits = "".join(filter(str.isdigit, tp_val))
            if digits and int(digits) > 0: stock_info["targetPrice"] = f"{int(digits):,}"

        for info in res_integ.get("totalInfos", []):
            k, c = str(info.get("key", "")).lower(), str(info.get("code", "")).lower()
            n, t = str(info.get("name", "")).lower(), str(info.get("title", "")).lower()
            val = str(info.get("value", "-")).strip()
            
            if val == "-" or not val: continue
            comb = f"{k} {c} {n} {t}"
            
            if any(x in comb for x in ["marketvalue", "marketsum", "시가총액", "시총"]) and stock_info["marketCap"] == "-":
                stock_info["marketCap"] = val
            elif any(x in comb for x in ["상장주식수", "주식수"]) and stock_info["totalShares"] == 0:
                digits = "".join(filter(str.isdigit, val.split('/')[0]))
                if digits and int(digits) > 0:
                    stock_info["totalShares"] = int(digits)
            elif any(x in comb for x in ["foreign", "외국인", "외인"]) and stock_info["foreignRate"] == "-":
                stock_info["foreignRate"] = val
            elif any(x in comb for x in ["cnsper", "추정per"]):
                stock_info["fwdPer"] = val.replace("배", "")
            elif "per" in comb and not any(x in comb for x in ["cns", "추정", "fwd"]) and stock_info["per"] == "-":
                stock_info["per"] = val.replace("배", "")
            elif "pbr" in comb and stock_info["pbr"] == "-":
                stock_info["pbr"] = val.replace("배", "")
            elif ("dividend" in comb or "배당" in comb) and stock_info["dividend"] == "-":
                stock_info["dividend"] = val if "%" in val else f"{val}%"
            elif ("target" in comb or "목표" in comb) and stock_info["targetPrice"] == "-":
                digits = "".join(filter(str.isdigit, val))
                if digits and int(digits) > 0: stock_info["targetPrice"] = f"{int(digits):,}"
    except: pass

    # 유동주식비율은 7일 이내 정상 캐시가 있으면 재사용하고, 없을 때만 WiseReport에서 수집한다.
    cached_ff = get_cached_free_float(ticker, max_age_days=7)
    if cached_ff:
        stock_info["freeFloatRate"] = cached_ff["freeFloatRate"]
        stock_info["freeFloatSource"] = cached_ff.get("freeFloatSource") or "WiseReport company overview"
        stock_info["freeFloatStatus"] = "OK"
        stock_info["freeFloatUpdatedAt"] = cached_ff["freeFloatUpdatedAt"]
        stock_info["freeFloatUrl"] = cached_ff.get("freeFloatUrl")

        cached_float_shares = int(cached_ff.get("floatingShares") or 0)
        if cached_float_shares > 0:
            stock_info["floatingShares"] = cached_float_shares
            stock_info["floatingSharesMethod"] = cached_ff.get("floatingSharesMethod") or "CACHED"
        elif stock_info["totalShares"] > 0:
            rate_num = float(str(cached_ff["freeFloatRate"]).replace("%", "").strip())
            stock_info["floatingShares"] = round(stock_info["totalShares"] * rate_num / 100)
            stock_info["floatingSharesMethod"] = "TOTAL_SHARES_X_RATE"
    else:
        try:
            found_rate, found_float_shares, found_source, found_url = fetch_free_float_from_wisereport(
                session, ticker
            )
            if found_rate is not None:
                stock_info["freeFloatRate"] = f"{found_rate:.2f}%"
                stock_info["freeFloatSource"] = found_source
                stock_info["freeFloatStatus"] = "OK"
                stock_info["freeFloatUpdatedAt"] = datetime.now().isoformat(timespec="seconds")
                stock_info["freeFloatUrl"] = found_url

                # 원천 페이지가 유동주식수를 함께 제공하면 그 수치를 우선 사용한다.
                if found_float_shares is not None and found_float_shares > 0:
                    stock_info["floatingShares"] = int(found_float_shares)
                    stock_info["floatingSharesMethod"] = "SOURCE_DIRECT"
                elif stock_info["totalShares"] > 0:
                    stock_info["floatingShares"] = round(
                        stock_info["totalShares"] * found_rate / 100
                    )
                    stock_info["floatingSharesMethod"] = "TOTAL_SHARES_X_RATE"
            else:
                stock_info["freeFloatStatus"] = (
                    "REQUEST_ERROR" if str(found_source).startswith("REQUEST_ERROR") else "UNAVAILABLE"
                )
                stock_info["freeFloatSource"] = found_source
                stock_info["freeFloatUrl"] = found_url
        except Exception as e:
            stock_info["freeFloatStatus"] = "ERROR"
            stock_info["freeFloatSource"] = f"{e.__class__.__name__}: {e}"
            print(f"[{ticker}] 유동비율 수집 오류: {e}")

    # 기존 네이버 HTML 백업은 목표주가/배당/PER/PBR 중 비어있는 값이 있을 때만 실행한다.
    if any(stock_info[k] == "-" for k in ("targetPrice", "dividend", "per", "pbr")):
        try:
            naver_html_response = session.get(
                f"https://finance.naver.com/item/main.naver?code={ticker}",
                timeout=10,
                allow_redirects=True,
            )
            html = naver_html_response.text

            if stock_info["targetPrice"] == "-":
                idx = html.find("목표주가")
                if idx != -1:
                    nums = re.findall(r"[\d,]{4,}", html[idx:idx + 200])
                    for n in nums:
                        clean_n = n.replace(",", "").strip()
                        if clean_n.isdigit() and int(clean_n) > 0:
                            stock_info["targetPrice"] = f"{int(clean_n):,}"
                            break

            if stock_info["dividend"] == "-":
                idx = html.find("배당수익률")
                if idx != -1:
                    nums = re.findall(r">\s*([\d.]+)\s*<", html[idx:idx + 200])
                    for n in nums:
                        if n.replace(".", "", 1).isdigit():
                            stock_info["dividend"] = n + "%"
                            break

            if stock_info["per"] == "-":
                idx = html.find("PER")
                if idx != -1:
                    match = re.search(r"<em[^>]*>([\d.]+)</em>", html[idx:idx + 200])
                    if match:
                        stock_info["per"] = match.group(1)

            if stock_info["pbr"] == "-":
                idx = html.find("PBR")
                if idx != -1:
                    match = re.search(r"<em[^>]*>([\d.]+)</em>", html[idx:idx + 200])
                    if match:
                        stock_info["pbr"] = match.group(1)
        except Exception as e:
            print(f"[{ticker}] 네이버 보조 HTML 요청 실패: {e}")

    # 재무제표 
    try:
        fin_info = res_fin.get("financeInfo", {})
        if fin_info and "trTitleList" in fin_info and "rowList" in fin_info:
            tr_list, r_list = fin_info["trTitleList"], fin_info["rowList"]
            valid_cols = tr_list[-5:]
            keys = [item.get("key", "") for item in valid_cols]
            years = []
            for item in valid_cols:
                y_text = item.get("title", "")
                if item.get("isConsensus") == "Y" and "(E)" not in y_text: y_text += "(E)"
                years.append(y_text)
            stock_info["finance"]["years"] = years
            
            def get_fin_valid(keyword):
                for row in r_list:
                    if keyword in row.get("title", ""):
                        return [str(row.get("columns", {}).get(k, {}).get("value", "-")) for k in keys]
                return ["-"] * len(keys)

            stock_info["finance"]["revs"] = get_fin_valid("매출액")
            stock_info["finance"]["ops"] = get_fin_valid("영업이익")
            stock_info["finance"]["opMs"] = get_fin_valid("영업이익률")
            stock_info["finance"]["npMs"] = get_fin_valid("순이익률")
            stock_info["finance"]["debts"] = get_fin_valid("부채비율")
            stock_info["finance"]["epss"] = get_fin_valid("EPS")
    except: pass

    # PEG 계산
    try:
        target_per = stock_info["fwdPer"] if stock_info["fwdPer"] != "-" else stock_info["per"]
        per_float = float(str(target_per).replace(',', ''))
        eps_valid = []
        for e in stock_info["finance"]["epss"]:
            clean_e = str(e).replace(',', '').strip()
            if clean_e and clean_e != "-":
                try: eps_valid.append(float(clean_e))
                except: pass
            
        if per_float > 0 and len(eps_valid) >= 2:
            eps_current, eps_prev = eps_valid[-1], eps_valid[-2]
            if eps_current > 0 and eps_prev > 0:
                growth = ((eps_current - eps_prev) / eps_prev) * 100
                if growth > 0:
                    stock_info["peg"] = f"{per_float / growth:.2f}배"
                    stock_info["pegDesc"] = f"EPS 성장률(+{growth:.1f}%) 반영"
                else: stock_info["pegDesc"] = "EPS 역성장"
            else: stock_info["pegDesc"] = "적자지속/흑자전환"
    except: pass

    # [보조 계산] 네이버 API에서 총주식수를 못 받았을 때 시가총액/현재가로 근사
    if stock_info["totalShares"] == 0 and stock_info["marketCap"] != "-" and stock_info["rawPrice"] > 0:
        try:
            mc_str = stock_info["marketCap"].replace(',', '').replace(' ', '')
            mc_won = 0
            if '조' in mc_str:
                parts = mc_str.split('조')
                mc_won += int(parts[0]) * 1000000000000
                if '억' in parts[1]: mc_won += int(parts[1].replace('억', '')) * 100000000
            elif '억' in mc_str:
                mc_won += int(mc_str.replace('억', '')) * 100000000
            
            if mc_won > 0:
                stock_info["totalShares"] = round(mc_won / stock_info["rawPrice"])
                if stock_info["freeFloatRate"] != "-":
                    fr_rate = float(stock_info["freeFloatRate"].replace("%", ""))
                    stock_info["floatingShares"] = round(
                        stock_info["totalShares"] * fr_rate / 100
                    )
        except Exception as e:
            print(f"[{ticker}] 역산 실패: {e}")

    # =========================================================================
    # 🌟 [최종 완벽 해결] 2026년 네이버 최신 수급 API 주소 반영 (/trend)
    # =========================================================================
    try:
        stock_info["foreignIncDays"] = 0
        stock_info["foreignNetBuy"] = 0
        stock_info["prevForeignRate"] = "-"
        
        # 🔥 핵심 원인 해결: 폐기된 investor/trend 주소를 최신 trend 주소로 변경
        api_url = f"https://m.stock.naver.com/api/stock/{ticker}/trend?page=1&pageSize=15"
        api_res = session.get(api_url, timeout=5)
        
        # 응답이 정상(200)일 때만 데이터 파싱
        if api_res.status_code == 200:
            res_json = api_res.json()
            items = res_json if isinstance(res_json, list) else res_json.get("items", [])
            
            if len(items) >= 2:
                # 1. 오늘(가장 최근) 데이터: 순매수 수량 & 소진율
                today = items[0]
                t_buy = str(today.get("foreignerPureBuyQuant", "0")).replace(",", "").replace("+", "")
                t_rate = str(today.get("foreignerHoldRatio", ""))
                
                if t_buy.replace("-", "").isdigit():
                    stock_info["foreignNetBuy"] = int(t_buy)
                if t_rate:
                    stock_info["foreignRate"] = t_rate
                    
                # 2. 어제(직전 거래일) 데이터: 증감 계산을 위한 전일 소진율
                prev = items[1]
                p_rate = str(prev.get("foreignerHoldRatio", ""))
                if p_rate:
                    stock_info["prevForeignRate"] = p_rate

                # 🌟 여기에 전일 거래량(prevVolume) 추출 로직 추가
                p_vol = str(prev.get("accumulatedTradingVolume", "")).replace(",", "").replace("+", "")
                if p_vol and p_vol.isdigit():
                    stock_info["prevVolume"] = int(p_vol)
                
                # 3. 외국인 연속 순매수 일수 계산
                consecutive = 0
                for row in items:
                    val = str(row.get("foreignerPureBuyQuant", "0")).replace(",", "").replace("+", "")
                    if val.replace("-", "").isdigit() and int(val) > 0:
                        consecutive += 1
                    else:
                        break
                stock_info["foreignIncDays"] = consecutive
        else:
            print(f"[{ticker}] 네이버 API 통신 거절 (상태코드: {api_res.status_code})")

    except Exception as e:
        print(f"[{ticker}] 수급 데이터 API 크롤링 에러: {e}")
    # =========================================================================

    return ticker, stock_info

# ================= 스크립트 실행 진입점 ================= #
if __name__ == "__main__":
    quant_data = {}
    if os.path.exists("quant_data.json"):
        try:
            with open("quant_data.json", "r", encoding="utf-8") as f:
                PREV_QUANT_DATA.update(json.load(f))
            print(f"📦 기존 quant_data.json 캐시 로드 완료 ({len(PREV_QUANT_DATA)}개 종목)")
        except Exception as e:
            print(f"⚠️ 기존 캐시 로드 생략: {e}")
    print(f"🚀 총 {len(TARGET_STOCKS)}개 주식 데이터 초고속 수집 및 퀀트 지표(MA, RSI, MACD, 주식수) 연산 시작...")
    start_time = time.time()
    
    # KRX 호출 없이 종목별 API/보조 계산으로 주식수 정보를 수집합니다.
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(fetch_stock_data, name, ticker): ticker for name, ticker in TARGET_STOCKS.items()}
        for future in futures:
            ticker, data = future.result()
            quant_data[ticker] = data

    # 👇 수정 후 (파일 용량 약 40% 감소 → 브라우저 로딩 빨라짐)
    with open("quant_data.json", "w", encoding="utf-8") as f:
        json.dump(quant_data, f, ensure_ascii=False, separators=(',', ':'))
        # 🌟 오늘 패턴에 해당하지 않는 옛날 차트 이미지 자동 삭제
    os.makedirs("charts", exist_ok=True)
    active_chart_files = {
        f"{t}.png" for t, item in quant_data.items() if item.get("hasPatternChart")
    }
    removed_count = 0
    for fname in os.listdir("charts"):
        if fname.endswith(".png") and fname not in active_chart_files:
            try:
                os.remove(os.path.join("charts", fname))
                removed_count += 1
            except OSError:
                pass
    today_chart_count = sum(
        1 for item in quant_data.values() if item.get("hasPatternChart") and item.get("chartToday")
    )
    print(f"🖼️ AI 작도 차트 정리 완료: 오늘 유효 차트 {len(active_chart_files)}개 (당일봉 반영 {today_chart_count}개) / 지난 차트 {removed_count}개 삭제")

    # 유동비율 수집 현황 별도 저장(실제 수집/미수집 종목 확인용)
    float_rows = []
    for ticker, item in quant_data.items():
        float_rows.append({
            "ticker": ticker,
            "name": item.get("name"),
            "totalShares": item.get("totalShares", 0),
            "freeFloatRate": item.get("freeFloatRate", "-"),
            "floatingShares": item.get("floatingShares", 0),
            "freeFloatStatus": item.get("freeFloatStatus", "UNKNOWN"),
            "freeFloatSource": item.get("freeFloatSource"),
            "freeFloatUpdatedAt": item.get("freeFloatUpdatedAt"),
            "floatingSharesMethod": item.get("floatingSharesMethod"),
            "freeFloatUrl": item.get("freeFloatUrl"),
        })
    pd.DataFrame(float_rows).to_csv(
        "free_float_report.csv", index=False, encoding="utf-8-sig"
    )
    ok_count = sum(1 for row in float_rows if row["freeFloatStatus"] == "OK")
    failed_count = len(float_rows) - ok_count
    print(f"📊 유동비율 실제 수집: {ok_count}/{len(float_rows)}개 (미수집/오류 {failed_count}개)")
    print("📁 free_float_report.csv 저장 완료")
    
    failed_rows = [row for row in float_rows if row["freeFloatStatus"] != "OK"]
    print(f"🔍 미수집/오류 종목 ({len(failed_rows)}개):")
    for r in failed_rows:
        print(f" - {r['ticker']} ({r['name']}) | status={r['freeFloatStatus']} | source={r['freeFloatSource']} | url={r['freeFloatUrl']}")
    
    end_time = time.time()
    print(f"✅ 데이터 수집 및 연산 완료! (소요 시간: {end_time - start_time:.2f}초) quant_data.json 저장됨.")

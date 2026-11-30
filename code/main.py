import io
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from pathlib import Path
import re


# =========================================================
# 1. 기본 설정
# =========================================================

st.set_page_config(
    page_title="온도에 따른 ESS 충전량과 방전량",
    page_icon="🔋",
    layout="wide"
)

st.title("🔋 온도에 따른 ESS 충전량과 방전량 분석")

st.write(
    """
    2024년부터 2025년까지 대전시의 ESS 월간 충전량과 방전량,
    월평균기온을 비교하여 온도에 따른 ESS 운영량의 변화 추세를 분석합니다.
    """
)


# =========================================================
# 2. 데이터 파일 위치
# =========================================================

BASE_DIR = Path(__file__).resolve().parent

DATA_DIRS = [
    BASE_DIR / "data",
    BASE_DIR.parent / "data",
    BASE_DIR,
    BASE_DIR.parent
]


def find_file(filename, pattern=None):

    for folder in DATA_DIRS:

        path = folder / filename

        if path.exists():
            return path

    if pattern:

        for folder in DATA_DIRS:

            if folder.exists():

                matches = sorted(folder.glob(pattern))

                if matches:
                    return matches[0]

    return None


ESS_2024_PATH = find_file(
    "지역별 에너지저장장치(ESS) 일단위 충전 및 방전 실적_2024.csv",
    "*ESS*2024*.csv"
)

ESS_2025_PATH = find_file(
    "지역별 에너지저장장치(ESS) 일단위 충전 및 방전 실적_2025.csv",
    "*ESS*2025*.csv"
)

TEMP_PATH = find_file(
    "ta_20261127150836.csv",
    "ta_*.csv"
)


# =========================================================
# 3. 파일 업로드
# =========================================================

with st.expander("📁 데이터 파일 업로드 및 확인"):

    st.write(
        "GitHub 저장소에 파일이 없다면 아래에서 직접 업로드할 수 있습니다."
    )

    upload_2024 = st.file_uploader(
        "ESS 2024년 CSV",
        type=["csv"],
        key="ess2024"
    )

    upload_2025 = st.file_uploader(
        "ESS 2025년 CSV",
        type=["csv"],
        key="ess2025"
    )

    upload_temp = st.file_uploader(
        "대전 기온 CSV",
        type=["csv"],
        key="temperature"
    )


# =========================================================
# 4. CSV 읽기
# =========================================================

def read_csv_flexible(source):

    if hasattr(source, "getvalue"):
        raw_data = source.getvalue()
    else:
        raw_data = Path(source).read_bytes()

    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:

        try:
            text = raw_data.decode(encoding)

            df = pd.read_csv(
                io.StringIO(text)
            )

            df.columns = (
                df.columns.astype(str).str.strip()
            )

            return df

        except (UnicodeDecodeError, pd.errors.ParserError):
            continue

    raise ValueError(
        "CSV 파일의 인코딩 또는 형식을 확인해 주세요."
    )


# =========================================================
# 5. 날짜 및 숫자 변환 함수
# =========================================================

def parse_daily_date(value):

    if pd.isna(value):
        return pd.NaT

    text = str(value).strip()

    digits = re.sub(r"\D", "", text)

    if len(digits) == 8:

        return pd.to_datetime(
            digits,
            format="%Y%m%d",
            errors="coerce"
        )

    return pd.to_datetime(
        text,
        errors="coerce"
    )


def parse_month(value):

    if pd.isna(value):
        return pd.NaT

    text = str(value).strip()

    match = re.search(
        r"(\d{4})\D?(\d{1,2})",
        text
    )

    if match:

        year = int(match.group(1))
        month = int(match.group(2))

        if 1 <= month <= 12:

            return pd.Period(
                f"{year}-{month:02d}",
                freq="M"
            )

    return pd.NaT


def to_number(series):

    return pd.to_numeric(
        series.astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("-", "", regex=False)
        .str.strip(),
        errors="coerce"
    )


# =========================================================
# 6. ESS 데이터 처리
# =========================================================

def load_ess(source_2024, source_2025):

    frames = []

    for source in [source_2024, source_2025]:

        df = read_csv_flexible(source)

        required = [
            "지역",
            "거래일",
            "충전량 합계(kWh)",
            "방전량 합계(kWh)"
        ]

        missing = [
            col for col in required
            if col not in df.columns
        ]

        if missing:

            raise ValueError(
                "ESS 데이터에 필요한 열이 없습니다: "
                + ", ".join(missing)
            )

        df["지역"] = df["지역"].astype(str).str.strip()

        df = df[
            df["지역"].str.contains(
                "대전",
                na=False
            )
        ].copy()

        df["날짜"] = df["거래일"].apply(
            parse_daily_date
        )

        df["충전량"] = to_number(
            df["충전량 합계(kWh)"]
        )

        df["방전량"] = to_number(
            df["방전량 합계(kWh)"]
        )

        df = df[
            (df["날짜"] >= "2024-01-01") &
            (df["날짜"] <= "2025-12-31")
        ].copy()

        frames.append(df)

    ess = pd.concat(
        frames,
        ignore_index=True
    )

    daily = (
        ess.groupby("날짜", as_index=False)
        .agg({
            "충전량": "sum",
            "방전량": "sum"
        })
    )

    daily["월"] = daily["날짜"].dt.to_period("M")

    return daily


# =========================================================
# 7. 기온 데이터 처리
# =========================================================

def load_temperature(source):

    df = read_csv_flexible(source)

    required = [
        "년월",
        "지점",
        "평균기온(℃)"
    ]

    missing = [
        col for col in required
        if col not in df.columns
    ]

    if missing:

        raise ValueError(
            "기온 데이터에 필요한 열이 없습니다: "
            + ", ".join(missing)
        )

    df["지점"] = pd.to_numeric(
        df["지점"],
        errors="coerce"
    )

    df = df[
        df["지점"] == 133
    ].copy()

    if df.empty:

        raise ValueError(
            "기온 데이터에서 대전 관측 지점 133을 찾지 못했습니다."
        )

    df["월"] = df["년월"].apply(
        parse_month
    )

    df["평균기온"] = to_number(
        df["평균기온(℃)"]
    )

    df = df.dropna(
        subset=["월", "평균기온"]
    )

    df = df[
        (df["월"] >= pd.Period("2024-01", freq="M")) &
        (df["월"] <= pd.Period("2025-12", freq="M"))
    ]

    monthly_temp = (
        df.groupby("월", as_index=False)
        ["평균기온"]
        .mean()
    )

    return monthly_temp


# =========================================================
# 8. 데이터 불러오기
# =========================================================

source_2024 = upload_2024 or ESS_2024_PATH
source_2025 = upload_2025 or ESS_2025_PATH
source_temp = upload_temp or TEMP_PATH

if (
    source_2024 is None
    or source_2025 is None
    or source_temp is None
):

    st.error(
        "분석에 필요한 CSV 파일을 찾지 못했습니다."
    )

    st.info(
        """
        ESS 2024년, ESS 2025년, 대전 기온 CSV 파일을
        업로드하거나 저장소의 data 폴더에 넣어 주세요.
        """
    )

    st.stop()


try:

    # 원본 CSV의 행·열 수 확인
    raw_ess_2024 = read_csv_flexible(source_2024)
    raw_ess_2025 = read_csv_flexible(source_2025)
    raw_temperature = read_csv_flexible(source_temp)

    ess_2024_rows = len(raw_ess_2024)
    ess_2025_rows = len(raw_ess_2025)
    ess_2024_cols = len(raw_ess_2024.columns)
    ess_2025_cols = len(raw_ess_2025.columns)
    temp_rows = len(raw_temperature)
    temp_cols = len(raw_temperature.columns)

    daejeon_2024_rows = (
        raw_ess_2024["지역"].astype(str).str.contains("대전", na=False).sum()
        if "지역" in raw_ess_2024.columns else 0
    )
    daejeon_2025_rows = (
        raw_ess_2025["지역"].astype(str).str.contains("대전", na=False).sum()
        if "지역" in raw_ess_2025.columns else 0
    )

    daily_ess = load_ess(
        source_2024,
        source_2025
    )

    temperature = load_temperature(
        source_temp
    )

except Exception as e:

    st.error(
        f"데이터 처리 중 오류가 발생했습니다: {e}"
    )

    st.stop()


if daily_ess.empty:

    st.error(
        "대전시 ESS 데이터를 찾지 못했습니다."
    )

    st.stop()


# =========================================================
# 9. 월별 ESS 데이터 만들기
# =========================================================

monthly_ess = (
    daily_ess.groupby("월", as_index=False)
    .agg(
        충전량합계=("충전량", "sum"),
        방전량합계=("방전량", "sum"),
        일평균충전량=("충전량", "mean"),
        일평균방전량=("방전량", "mean"),
        관측일수=("날짜", "nunique")
    )
)


# =========================================================
# 10. 기온과 ESS 데이터 합치기
# =========================================================

monthly = pd.merge(
    monthly_ess,
    temperature,
    on="월",
    how="inner"
)

monthly = monthly.sort_values(
    "월"
).reset_index(drop=True)

if len(monthly) < 3:

    st.error(
        "온도와 ESS 데이터가 일치하는 월이 3개월 미만입니다."
    )

    st.stop()


monthly["월표시"] = monthly["월"].astype(str)


# =========================================================
# 11. 계절 구분
# =========================================================

def get_season(month):

    if month in [3, 4, 5]:
        return "봄"

    elif month in [6, 7, 8]:
        return "여름"

    elif month in [9, 10, 11]:
        return "가을"

    else:
        return "겨울"


monthly["계절"] = monthly["월"].apply(
    lambda x: get_season(x.month)
)


# =========================================================
# 12. 회귀분석 함수
# =========================================================

def regression_analysis(data, x_col, y_col):

    temp = data[
        [x_col, y_col]
    ].dropna()

    if len(temp) < 2:

        return None

    x = temp[x_col].to_numpy(dtype=float)
    y = temp[y_col].to_numpy(dtype=float)

    if np.std(x) == 0:

        return None

    slope, intercept = np.polyfit(
        x,
        y,
        1
    )

    predicted = slope * x + intercept

    correlation = np.corrcoef(
        x,
        y
    )[0, 1]

    r_squared = 1 - (
        np.sum((y - predicted) ** 2)
        / np.sum((y - np.mean(y)) ** 2)
    ) if np.sum((y - np.mean(y)) ** 2) != 0 else np.nan

    return {
        "slope": slope,
        "intercept": intercept,
        "correlation": correlation,
        "r_squared": r_squared,
        "x": x,
        "y": y,
        "count": len(temp)
    }


# =========================================================
# 13. 산점도와 회귀 추세선 함수 (세로축 0부터 시작 설정)
# =========================================================

def make_scatter(data, y_col, title, y_title):

    result = regression_analysis(
        data,
        "평균기온",
        y_col
    )

    if result is None:
        return None, None

    x = result["x"]
    y = result["y"]

    x_line = np.linspace(
        x.min(),
        x.max(),
        100
    )

    y_line = (
        result["slope"] * x_line
        + result["intercept"]
    )

    fig = go.Figure()

    # 실제 관측값
    fig.add_trace(
        go.Scatter(
            x=x,
            y=y,
            mode="markers",
            name="실제 관측값",
            marker=dict(
                size=10,
                opacity=0.75
            )
        )
    )

    # 회귀 추세선
    fig.add_trace(
        go.Scatter(
            x=x_line,
            y=y_line,
            mode="lines",
            name="회귀 추세선",
            line=dict(
                width=3,
                dash="solid"
            )
        )
    )

    fig.update_layout(
        title=title,
        xaxis_title="월평균기온 (℃)",
        yaxis_title=y_title,
        yaxis=dict(
            rangemode="tozero",
            separatethousands=True
        ),
        height=480,
        hovermode="closest"
    )

    return fig, result


# =========================================================
# 14. 전체 데이터 요약
# =========================================================

st.header("📊 분석 데이터 요약")

col1, col2, col3, col4 = st.columns(4)

col1.metric(
    "분석 지역",
    "대전시"
)

col2.metric(
    "분석 기간",
    "2024~2025년"
)

col3.metric(
    "분석 월 수",
    f"{len(monthly)}개월"
)

col4.metric(
    "관측 지점",
    "133번"
)

st.caption(
    "월별 평균기온과 ESS 월간 충전량·방전량이 모두 존재하는 월만 분석했습니다."
)

with st.expander("📚 데이터 출처 및 원본 데이터 규모", expanded=True):
    st.markdown(
        """
        - ESS 자료: [공공데이터포털 - 한국전력거래소 지역별 ESS 일단위 충전 및 방전 실적](https://www.data.go.kr/data/15119066/fileData.do)
        - 기온 자료: 기상청 기상자료개방포털에서 내려받은 대전 관측 지점(133번) 월평균기온 자료
        - 분석 기간: 2024년 1월~2025년 12월
        """
    )
    source_table = pd.DataFrame({
        "자료": ["ESS 2024년 원본", "ESS 2025년 원본", "기온 원본"],
        "행 수": [ess_2024_rows, ess_2025_rows, temp_rows],
        "열 수": [ess_2024_cols, ess_2025_cols, temp_cols]
    })
    st.dataframe(source_table, use_container_width=True, hide_index=True)
    st.write(
        f"대전 지역 ESS 원본 행 수: 2024년 {daejeon_2024_rows:,}행, "
        f"2025년 {daejeon_2025_rows:,}행"
    )
    st.caption(
        "원본 ESS CSV에는 여러 지역의 자료가 포함되어 있으므로, "
        "대전 지역을 선택한 뒤 날짜별로 충전량과 방전량을 합산했습니다."
    )

with st.expander("🧹 데이터 전처리 및 품질 확인"):
    # IQR 기준으로 이상치 후보만 표시하고 실제 측정값은 삭제하거나 수정하지 않음
    def count_iqr_candidates(series):
        values = pd.to_numeric(series, errors="coerce").dropna()
        if len(values) < 4:
            return 0
        q1 = values.quantile(0.25)
        q3 = values.quantile(0.75)
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        return int(((values < lower) | (values > upper)).sum())

    charge_iqr_candidates = count_iqr_candidates(daily_ess["충전량"])
    discharge_iqr_candidates = count_iqr_candidates(daily_ess["방전량"])

    preprocessing_table = pd.DataFrame({
        "확인 항목": [
            "대전 ESS 날짜별 데이터",
            "월별 ESS 데이터",
            "기온 데이터(대전 133번)",
            "기온과 ESS가 모두 존재하는 월",
            "충전량이 0인 날짜",
            "방전량이 0인 날짜",
            "충전량 이상치 후보(IQR)",
            "방전량 이상치 후보(IQR)",
            "월별 분석 데이터의 결측값"
        ],
        "확인 결과": [
            f"{len(daily_ess):,}행",
            f"{len(monthly_ess):,}개월",
            f"{len(temperature):,}개월",
            f"{len(monthly):,}개월",
            f"{(daily_ess['충전량'] == 0).sum():,}건",
            f"{(daily_ess['방전량'] == 0).sum():,}건",
            f"{charge_iqr_candidates:,}건",
            f"{discharge_iqr_candidates:,}건",
            f"{int(monthly[['평균기온', '충전량합계', '방전량합계']].isna().sum().sum()):,}개"
        ]
    })
    st.dataframe(preprocessing_table, use_container_width=True, hide_index=True)
    st.markdown(
        """
        **전처리 방법**
        - 지역 열에서 대전 자료만 선택하고 거래일을 날짜 형식으로 변환했습니다.
        - 일별 충전량과 방전량을 월별 합계로 집계했습니다.
        - 기온 자료에서 관측 지점 133번(대전)을 선택하고 연월을 월 단위로 변환했습니다.
        - 연월을 기준으로 ESS와 기온 자료를 결합했습니다.
        - 충전량·방전량의 0은 실제 관측값일 수 있으므로 임의로 결측치로 바꾸거나 삭제하지 않았습니다.
        - IQR(사분위 범위)의 1.5배 기준으로 이상치 후보를 세었지만, 실제 값일 가능성이 있어 삭제하거나 상한값으로 대체하지 않았습니다.
        - 결합 후 분석에 필요한 값이 모두 존재하는 월을 분석에 사용했습니다.
        """
    )


# =========================================================
# 15. 온도와 충전량의 관계 (세로축: 월 충전량 합계)
# =========================================================

st.header("1. 🌡️ 온도와 ESS 월간 충전량의 관계")

st.write(
    """
    평균기온과 ESS 월 충전량 합계 사이의 관계를
    산점도와 선형회귀 추세선으로 분석합니다.
    """
)

fig_charge, charge_result = make_scatter(
    monthly,
    "충전량합계",
    "평균기온과 ESS 월 충전량 합계의 관계",
    "월 충전량 합계 (kWh)"
)

if fig_charge is not None:

    st.plotly_chart(
        fig_charge,
        use_container_width=True
    )

    c1, c2, c3 = st.columns(3)

    c1.metric(
        "상관계수",
        f"{charge_result['correlation']:.3f}"
    )

    c2.metric(
        "결정계수 R²",
        f"{charge_result['r_squared']:.3f}"
    )

    c3.metric(
        "회귀선 기울기",
        f"{charge_result['slope']:,.3f}"
    )

    st.info(
        f"회귀식: 월 충전량 = {charge_result['slope']:,.3f} × "
        f"평균기온 + ({charge_result['intercept']:,.3f})"
    )

    st.write(
        f"""
        **분석 결과**

        기온이 1℃ 상승할 때 월 충전량 합계의 회귀 추정값은
        약 **{charge_result['slope']:,.3f} kWh** 변하는 것으로 나타납니다.

        상관계수는 **{charge_result['correlation']:.3f}**입니다.
        """
    )


# =========================================================
# 16. 온도와 방전량의 관계 (세로축: 월 방전량 합계)
# =========================================================

st.header("2. 🌡️ 온도와 ESS 월간 방전량의 관계")

st.write(
    """
    평균기온과 ESS 월 방전량 합계 사이의 관계를
    산점도와 선형회귀 추세선으로 분석합니다.
    """
)

fig_discharge, discharge_result = make_scatter(
    monthly,
    "방전량합계",
    "평균기온과 ESS 월 방전량 합계의 관계",
    "월 방전량 합계 (kWh)"
)

if fig_discharge is not None:

    st.plotly_chart(
        fig_discharge,
        use_container_width=True
    )

    c1, c2, c3 = st.columns(3)

    c1.metric(
        "상관계수",
        f"{discharge_result['correlation']:.3f}"
    )

    c2.metric(
        "결정계수 R²",
        f"{discharge_result['r_squared']:.3f}"
    )

    c3.metric(
        "회귀선 기울기",
        f"{discharge_result['slope']:,.3f}"
    )

    st.info(
        f"회귀식: 월 방전량 = {discharge_result['slope']:,.3f} × "
        f"평균기온 + ({discharge_result['intercept']:,.3f})"
    )

    st.write(
        f"""
        **분석 결과**

        기온이 1℃ 상승할 때 월 방전량 합계의 회귀 추정값은
        약 **{discharge_result['slope']:,.3f} kWh** 변하는 것으로 나타납니다.

        상관계수는 **{discharge_result['correlation']:.3f}**입니다.
        """
    )


# =========================================================
# 17. 월별 기온과 ESS 충전량·방전량 비교 (세로축: 월 합계)
# =========================================================

st.header("3. 📈 월별 기온과 ESS 충·방전량 추세")

st.write(
    """
    월별 평균기온과 ESS의 월 충전량 합계 및 월 방전량 합계를
    하나의 그래프에서 비교합니다.
    """
)

fig_month = make_subplots(
    specs=[[{"secondary_y": True}]]
)

# 기온
fig_month.add_trace(
    go.Scatter(
        x=monthly["월표시"],
        y=monthly["평균기온"],
        name="평균기온",
        mode="lines+markers",
        line=dict(width=3)
    ),
    secondary_y=False
)

# 월 충전량 합계
fig_month.add_trace(
    go.Scatter(
        x=monthly["월표시"],
        y=monthly["충전량합계"],
        name="월 충전량 합계",
        mode="lines+markers"
    ),
    secondary_y=True
)

# 월 방전량 합계
fig_month.add_trace(
    go.Scatter(
        x=monthly["월표시"],
        y=monthly["방전량합계"],
        name="월 방전량 합계",
        mode="lines+markers"
    ),
    secondary_y=True
)

fig_month.update_layout(
    height=550,
    hovermode="x unified",
    legend=dict(
        orientation="h",
        y=1.12
    )
)

fig_month.update_xaxes(
    title_text="연도와 월"
)

fig_month.update_yaxes(
    title_text="평균기온 (℃)",
    secondary_y=False
)

fig_month.update_yaxes(
    title_text="ESS 월 충전량·방전량 합계 (kWh)",
    rangemode="tozero",
    separatethousands=True,
    secondary_y=True
)

st.plotly_chart(
    fig_month,
    use_container_width=True
)


# =========================================================
# 18. 계절별 분석 (세로축: 월 합계의 계절별 평균)
# =========================================================

st.header("4. 🍀 계절별 ESS 충전량과 방전량")

st.write(
    """
    봄, 여름, 가을, 겨울로 나누어
    계절별 평균기온과 월간 ESS 충전량 및 방전량 평균을 비교합니다.
    """
)

season_order = [
    "봄",
    "여름",
    "가을",
    "겨울"
]

seasonal = (
    monthly.groupby("계절")
    .agg(
        평균기온=("평균기온", "mean"),
        평균충전량=("충전량합계", "mean"),
        평균방전량=("방전량합계", "mean")
    )
    .reindex(season_order)
    .dropna()
    .reset_index()
)

fig_season = make_subplots(
    specs=[[{"secondary_y": True}]]
)

fig_season.add_trace(
    go.Bar(
        x=seasonal["계절"],
        y=seasonal["평균충전량"],
        name="월평균 충전량 합계"
    ),
    secondary_y=False
)

fig_season.add_trace(
    go.Bar(
        x=seasonal["계절"],
        y=seasonal["평균방전량"],
        name="월평균 방전량 합계"
    ),
    secondary_y=False
)

fig_season.add_trace(
    go.Scatter(
        x=seasonal["계절"],
        y=seasonal["평균기온"],
        name="평균기온",
        mode="lines+markers",
        line=dict(width=3)
    ),
    secondary_y=True
)

fig_season.update_layout(
    barmode="group",
    height=500,
    legend=dict(
        orientation="h",
        y=1.12
    )
)

fig_season.update_xaxes(
    title_text="계절"
)

fig_season.update_yaxes(
    title_text="월평균 충전량·방전량 합계 (kWh)",
    rangemode="tozero",
    separatethousands=True,
    secondary_y=False
)

fig_season.update_yaxes(
    title_text="평균기온 (℃)",
    secondary_y=True
)

st.plotly_chart(
    fig_season,
    use_container_width=True
)

st.subheader("계절별 분석 데이터")

st.dataframe(
    seasonal.style.format({
        "평균기온": "{:.2f}",
        "평균충전량": "{:,.2f}",
        "평균방전량": "{:,.2f}"
    }),
    use_container_width=True,
    hide_index=True
)


# =========================================================
# 19. 상관관계 비교 (월 합계 기준)
# =========================================================

st.header("5. 🔍 온도와 ESS 충·방전량의 상관관계")

correlation_df = monthly[
    [
        "평균기온",
        "충전량합계",
        "방전량합계"
    ]
].corr()

correlation_df.index = [
    "평균기온",
    "월 충전량 합계",
    "월 방전량 합계"
]

correlation_df.columns = [
    "평균기온",
    "월 충전량 합계",
    "월 방전량 합계"
]

st.write(
    "상관계수는 두 변수의 관계가 얼마나 강하고 어느 방향인지를 나타냅니다."
)

st.dataframe(
    correlation_df.style.format("{:.3f}"),
    use_container_width=True
)

fig_corr = go.Figure(
    data=go.Heatmap(
        z=correlation_df.values,
        x=correlation_df.columns,
        y=correlation_df.index,
        zmin=-1,
        zmax=1,
        colorscale="RdBu",
        text=np.round(
            correlation_df.values,
            2
        ),
        texttemplate="%{text}",
        colorbar=dict(
            title="상관계수"
        )
    )
)

fig_corr.update_layout(
    title="ESS 월간 충·방전량 합계와 평균기온의 상관관계",
    height=430
)

st.plotly_chart(
    fig_corr,
    use_container_width=True
)


# =========================================================
# 20. 기준 모델과 선형회귀 모델 평가
# =========================================================

st.header("6. 🧪 기준 모델과 선형회귀 모델 성능 비교")

st.write(
    "시간 순서를 유지하여 앞의 18개월을 학습 데이터, 마지막 6개월을 "
    "평가 데이터로 나누고 기준 모델과 선형회귀 모델의 예측 오차를 비교합니다."
)

if len(monthly) >= 8:
    split_index = max(2, int(len(monthly) * 0.75))
    train_data = monthly.iloc[:split_index].copy()
    test_data = monthly.iloc[split_index:].copy()

    def evaluate_models(train_df, test_df, target_col):
        x_train = train_df["평균기온"].to_numpy(dtype=float)
        y_train = train_df[target_col].to_numpy(dtype=float)
        x_test = test_df["평균기온"].to_numpy(dtype=float)
        y_test = test_df[target_col].to_numpy(dtype=float)

        # 기준 모델: 학습 데이터의 종속변수 평균을 예측값으로 사용
        baseline_pred = np.full(len(y_test), np.mean(y_train))

        # 후보 모델: 학습 데이터로 단순 선형회귀 학습
        if np.std(x_train) == 0:
            linear_pred = np.full(len(y_test), np.mean(y_train))
            equation = "학습 데이터의 기온 변화가 없어 평균값 사용"
        else:
            slope, intercept = np.polyfit(x_train, y_train, 1)
            linear_pred = slope * x_test + intercept
            equation = f"y = {slope:,.3f}x + ({intercept:,.3f})"

        def metrics(y_true, y_pred):
            mae = float(np.mean(np.abs(y_true - y_pred)))
            rmse = float(np.sqrt(np.mean((y_true - y_pred) ** 2)))
            denominator = float(np.sum((y_true - np.mean(y_true)) ** 2))
            r2 = (
                float(1 - np.sum((y_true - y_pred) ** 2) / denominator)
                if denominator != 0 else np.nan
            )
            return mae, rmse, r2

        baseline_scores = metrics(y_test, baseline_pred)
        linear_scores = metrics(y_test, linear_pred)

        result_table = pd.DataFrame({
            "모델": ["기준 모델(학습 평균)", "선형회귀 모델"],
            "MAE(kWh)": [baseline_scores[0], linear_scores[0]],
            "RMSE(kWh)": [baseline_scores[1], linear_scores[1]],
            "R²": [baseline_scores[2], linear_scores[2]]
        })

        return result_table, equation, len(train_df), len(test_df)

    charge_eval, charge_equation, train_count, test_count = evaluate_models(
        train_data, test_data, "충전량합계"
    )
    discharge_eval, discharge_equation, _, _ = evaluate_models(
        train_data, test_data, "방전량합계"
    )

    st.caption(
        f"학습 데이터: {train_count}개월({train_data['월표시'].iloc[0]}~"
        f"{train_data['월표시'].iloc[-1]}) / "
        f"평가 데이터: {test_count}개월({test_data['월표시'].iloc[0]}~"
        f"{test_data['월표시'].iloc[-1]})"
    )

    st.subheader("충전량 예측 성능")
    st.dataframe(
        charge_eval.style.format({
            "MAE(kWh)": "{:,.2f}",
            "RMSE(kWh)": "{:,.2f}",
            "R²": "{:.3f}"
        }),
        use_container_width=True,
        hide_index=True
    )
    st.caption(f"학습 데이터로 만든 회귀식: {charge_equation}")

    st.subheader("방전량 예측 성능")
    st.dataframe(
        discharge_eval.style.format({
            "MAE(kWh)": "{:,.2f}",
            "RMSE(kWh)": "{:,.2f}",
            "R²": "{:.3f}"
        }),
        use_container_width=True,
        hide_index=True
    )
    st.caption(f"학습 데이터로 만든 회귀식: {discharge_equation}")

    st.info(
        "MAE와 RMSE는 작을수록 예측 오차가 작습니다. "
        "평가 데이터가 6개월로 적기 때문에 성능 수치는 참고용으로 해석해야 합니다. "
        "앞서 표시한 전체 데이터 회귀 추세선과 여기의 평가는 목적이 다릅니다."
    )
else:
    st.warning("모델 평가를 위해서는 월별 데이터가 최소 8개월 이상 필요합니다.")


# =========================================================
# 21. 원본 분석 데이터
# =========================================================

with st.expander("📋 분석에 사용한 월별 데이터 확인"):

    display_df = monthly[
        [
            "월표시",
            "평균기온",
            "충전량합계",
            "방전량합계",
            "일평균충전량",
            "일평균방전량",
            "관측일수",
            "계절"
        ]
    ].copy()

    display_df.columns = [
        "연월",
        "평균기온(℃)",
        "월 충전량 합계(kWh)",
        "월 방전량 합계(kWh)",
        "일평균 충전량(kWh)",
        "일평균 방전량(kWh)",
        "관측일수",
        "계절"
    ]

    st.dataframe(
        display_df,
        use_container_width=True,
        hide_index=True
    )


# =========================================================
# 22. 데이터 처리 기준
# =========================================================

with st.expander("📌 데이터 처리 및 분석 기준"):

    st.markdown(
        """
        **1. 분석 지역**

        - 대전시 ESS 데이터만 사용
        - 기온 관측 지점은 133번 사용

        **2. 분석 기간**

        - 2024년 1월부터 2025년 12월까지

        **3. 데이터 처리**

        - ESS 일별 충전량과 방전량을 날짜별로 정리
        - ESS 데이터를 월 합계(kWh)로 집계하여 세로축 기준으로 사용
        - 기온 데이터는 월평균기온 사용
        - 연월을 기준으로 두 데이터를 결합

        **4. 분석 방법**

        - 회귀분석: 온도와 월간 충전량·방전량 합계의 추세 확인
        - 연관분석: 피어슨 상관계수 계산
        - 계절별 비교: 봄·여름·가을·겨울의 월평균 합계 비교
        - 모델 평가: 앞 기간으로 학습하고 마지막 기간으로 평가
        - 기준 모델: 학습 데이터의 평균값을 예측값으로 사용
        - 후보 모델: 월평균기온을 입력값으로 하는 단순 선형회귀

        **5. 주의 사항**

        - 0인 충전량과 방전량은 실제 관측값일 수 있으므로
          임의로 삭제하지 않음
        - 결측값은 분석에 필요한 열을 기준으로 처리
        - 상관관계가 있다고 해서 인과관계가 증명되는 것은 아님
        - 분석에 사용된 월별 관측값은 최대 24개
        """
    )


st.caption(
    "분석 자료: 2024~2025년 대전시 ESS 일별 실적 및 대전 월평균기온"
)

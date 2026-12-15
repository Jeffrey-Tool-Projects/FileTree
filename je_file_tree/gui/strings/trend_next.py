"""Localized controls and feedback."""

_LABELS = {
    "trend_time": (
        "Observed",
        "觀測時間",
        "观测时间",
        "観測日時",
        "관측 시간",
    ),
    "trend_history": (
        "Health history",
        "健康紀錄",
        "健康记录",
        "状態の履歴",
        "상태 기록",
    ),
    "trend_temperature": (
        "Temperature (°C)",
        "溫度 (°C)",
        "温度 (°C)",
        "温度 (°C)",
        "온도 (°C)",
    ),
    "trend_wear": (
        "Wear (%)",
        "耗損 (%)",
        "磨损 (%)",
        "消耗率 (%)",
        "마모도 (%)",
    ),
    "trend_hours": (
        "Power-on hours",
        "通電時數",
        "通电小时",
        "通電時間",
        "사용 시간",
    ),
    "trend_writes": (
        "OS write counter",
        "系統寫入計數",
        "系统写入计数",
        "OS 書込量",
        "OS 쓰기 카운터",
    ),
    "trend_record": (
        "Keep the last 90 disk readings",
        "保留最近 90 筆磁碟讀數",
        "保留最近 90 条磁盘读数",
        "直近90件の測定値を保存",
        "최근 90개 디스크 측정값 보관",
    ),
    "trend_hint": (
        "Write counters can reset. Samples are grouped by device address, model, capacity and bus. "
        "Replacing a disk with the same model may combine readings.",
        "系統寫入計數可能重設。依裝置位置、型號、容量和匯流排分組，更換相同規格的磁碟可能合併紀錄。",
        "系统写入计数可能重置。按设备位置、型号、容量和总线分组，更换同规格磁盘可能合并记录。",
        "書込量はリセットされることがあります。デバイス位置、型番、容量、バスが一致する交換用ディスクは同じ履歴に含まれます。",
        "쓰기 카운터는 초기화될 수 있습니다. "
        "장치 주소, 모델, 용량, 버스가 같은 디스크로 교체하면 기록이 합쳐질 수 있습니다.",
    ),
    "trend_days": (
        "About {days} days left",
        "預估剩餘 {days} 天",
        "预计剩余 {days} 天",
        "残り約 {days} 日",
        "약 {days}일 남음",
    ),
    "trend_consistent": (
        "Consistent growth trend",
        "趨勢較穩定",
        "趋势较稳定",
        "安定した傾向",
        "일관된 추세",
    ),
    "trend_limited": (
        "Limited or variable observations",
        "觀測不足或波動較大",
        "观测不足或波动较大",
        "観測が少ないか変動が大きい状態",
        "자료 부족 또는 큰 변동",
    ),
    "trend_surge": (
        "Unusual growth since the last reading",
        "自上次觀測起用量異常增加",
        "自上次观测起用量异常增加",
        "前回から使用量が急増",
        "이전 측정 이후 사용량 급증",
    ),
}

STRINGS = {code: {key: values[i] for key, values in _LABELS.items()}
           for i, code in enumerate(("en", "zh-TW", "zh-CN", "ja", "ko"))}

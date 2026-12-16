"""Localized controls and feedback."""

_LABELS = {
    "volume_reserve": (
        "Free space threshold", "可用空間門檻", "可用空间阈值", "空き容量のしきい値", "여유 공간 기준"),
    "volume_inherit": ("Global", "沿用全域", "沿用全局", "共通設定", "전역 설정"),
    "volume_apply": ("Apply to drive", "套用至此磁碟", "应用到此磁盘", "ドライブに適用", "이 드라이브에 적용"),
    "volume_shortfall": (
        "Short by {amount}", "尚缺 {amount}", "还差 {amount}", "あと {amount} 必要", "{amount} 부족"),
    "volume_below": (
        "Below free space threshold · {roots}", "低於可用空間門檻 · {roots}", "低于可用空间阈值 · {roots}",
        "空き容量がしきい値未満 · {roots}", "여유 공간 기준 미달 · {roots}"),
    "volume_reserve_hint": (
        "Set a 1–50% free space warning for this drive. Choose Global for the shared threshold. "
        "Tray alerts require background monitoring.",
        "為這顆磁碟設定 1–50% 可用空間門檻，選「沿用全域」可恢復共用值。系統匣提醒需開啟背景監視。",
        "为此磁盘设置 1–50% 可用空间阈值，选择「沿用全局」可恢复共享值。托盘提醒需要开启后台监控。",
        "ドライブの空き容量のしきい値を 1～50% で設定します。共通設定に戻せます。"
        "通知にはバックグラウンド監視が必要です。",
        "드라이브 여유 공간 기준을 1~50%로 설정하거나 전역 설정을 사용하세요. "
        "트레이 알림은 백그라운드 모니터링이 필요합니다.",
    ),
    "trend_margin": (
        "SSD rated endurance remaining {percent}%", "SSD 額定耐寫餘量 {percent}%", "SSD 额定耐写余量 {percent}%",
        "SSD の定格耐久性の残り {percent}%", "SSD 정격 내구성 잔여율 {percent}%"),
    "trend_write_delta": (
        "Writes since prior reading", "較上次新增寫入量", "较上次新增写入量",
        "前回からの書込量", "이전 측정 이후 쓰기량"),
    "trend_counter_reset": (
        "Counter decreased", "計數器回退", "计数器回退", "カウンター減少", "카운터 감소"),

    "trend_resize": (
        "A capacity change over 1% starts a new series immediately.",
        "總容量變動超過 1% 時會立即開始新紀錄。",
        "总容量变化超过 1% 时会立即开始新记录。",
        "総容量が 1% を超えて変わると、すぐに新しい記録を開始します。",
        "전체 용량이 1% 넘게 바뀌면 즉시 새 기록을 시작합니다.",
    ),
    "trend_no_baseline": (
        "{days} d · No comparable reading within {hours} hours of the target",
        "近 {days} 天 · 對照時間前後 {hours} 小時內沒有讀數",
        "近 {days} 天 · 对照时间前后 {hours} 小时内没有读数",
        "{days} 日間 · 比較時点の前後 {hours} 時間に記録がありません",
        "최근 {days}일 · 비교 시점 전후 {hours}시간 이내 기록 없음",
    ),
    "trend_observed_change": (
        "{days} d · Used space {change} over {hours} h",
        "近 {days} 天 · 已用空間 {change}（實測間隔 {hours} 小時）",
        "近 {days} 天 · 已用空间 {change}（实测间隔 {hours} 小时）",
        "{days} 日間 · 使用量 {change}（実測間隔 {hours} 時間）",
        "최근 {days}일 · 사용량 {change} (측정 간격 {hours}시간)",
    ),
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

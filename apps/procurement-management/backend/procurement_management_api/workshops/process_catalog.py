"""Stable process identifiers; names from catalog APIs are mapped explicitly."""
PROCESSES = {
    'sheet_cut': ('钣金下料', 'sheet', '下料'),
    'sheet_bend': ('钣金折弯', 'sheet', '折弯'),
    'sheet_hardware': ('钣金五金', 'sheet', '五金'),
    'sheet_weld': ('钣金焊接', 'sheet', '焊接'),
    'sheet_polish': ('钣金抛光', 'sheet', '抛光'),
    'sheet_coat': ('钣金喷塑', 'sheet', '喷塑'),
    'wood': ('木工', 'wood', '木作'),
    'assembly': ('装配', 'assembly', '装配'),
}
ALIASES = {label: code for code, values in PROCESSES.items() for label in (code, values[0], values[2])}
ALIASES.update({'钣金激光': 'sheet_cut', '喷塑': 'sheet_coat'})


def code_for(value):
    return ALIASES.get(str(value or '').strip())


def options():
    return [{'code': code, 'name': value[0], 'workshopCode': value[1]} for code, value in PROCESSES.items()]

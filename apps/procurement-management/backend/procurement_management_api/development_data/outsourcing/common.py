from ..scenarios.common import Scenarios

DATASET = "procurement-outsourcing-scenarios-v1"
NOTE = "【委外场景】仅供开发调试，非真实合同、订单、发票或付款"


class OutsourcingScenarios(Scenarios):
    dataset = DATASET
    number_prefix = "DEV-OUT-"
    title_marker = "【委外场景】"
    note = NOTE

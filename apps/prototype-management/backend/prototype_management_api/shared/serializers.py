from .exceptions import DomainError


class RejectRemovedFieldsMixin:
    removed_fields = frozenset()

    def to_internal_value(self, data):
        removed = self.removed_fields & set(data)
        if removed:
            fields = "、".join(sorted(removed))
            raise DomainError(f"字段 {fields} 已移除，不再支持产品关联", code="REMOVED_PRODUCT_FIELD")
        return super().to_internal_value(data)

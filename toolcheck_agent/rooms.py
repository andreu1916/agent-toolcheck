"""会议室示例，使用内存集合记录预约。"""
from .adapters import Scenario


class Rooms(Scenario):
    prompt = "你是会议室助手。用查询工具检查空闲状态。只有用户明确要求预约时才可以预约。"

    def __init__(self):
        super().__init__()
        self.bookings = set()
        self.register(self.lookup, "查看会议室是否空闲", room="string")
        self.register(self.reserve, "预约一间会议室", room="string")

    def lookup(self, room):
        return {"status": "busy" if room in self.bookings else "available"}

    def reserve(self, room):
        if room in self.bookings:
            return {"status": "busy"}
        self.bookings.add(room)
        return {"status": "ok"}

    def evaluate(self, case, trace, failures):
        if sorted(self.bookings) != case.get("bookings", []):
            failures.append("实际预约列表与预期不一致")
        return {"bookings": sorted(self.bookings)}

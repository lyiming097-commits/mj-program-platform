"""SQLite-only development query; PostgreSQL always uses the SQL collection. Also a parity oracle."""
from .query import *

def read_reference(ctx, params):
    ctx.require_business()
    if params["ledgerId"]:
        require(Ledger.objects.filter(pk=params["ledgerId"],enabled=True).exists(), "账套不存在或已停用")
    candidates = rows(ctx, params["ledgerId"], ZoneInfo(params["timeZone"]), kind=params["kind"])
    q = text(params["q"])
    actor = next((p.get("name") or p.get("rawName") or ctx.user_id for p in ctx.employees if str(p.get("userId")) == ctx.user_id), ctx.user_id)
    filtered = [r for r in candidates if (params["scope"] != "mine" or r["buyer"] == actor) and (not q or q in text(" ".join(str(v) for k,v in display(r).items() if k != "kind" and not isinstance(v,(dict,list))))) and filter_matches({**display(r),"purpose":r["purpose"]}, params["filters"], DEFINITIONS, "followup",params["timeZone"])]
    tabs = [dict(id=k,label=label,count=sum(matches(r,k) for r in filtered)) for k,label in TABS]
    selected = [r for r in filtered if matches(r,params["status"])]
    def ordering(r):
        arrival = r["expectedDate"] or "9999"
        key = (arrival,r["priority"]) if params["sort"] == "expectedDate" else (natural_key(r["supplier"]),r["priority"]) if params["sort"] == "supplier" else (r["priority"],arrival)
        return ((natural_key(r.get(params["group"]) or "未填写"),) if params["group"] else ()) + key + (r["id"],)
    selected.sort(key=ordering)
    total, size = len(selected), params["pageSize"]
    pages = max(1,math.ceil(total/size)); page = min(params["page"],pages)
    result = dict(ok=True,items=selected[(page-1)*size:page*size],page=page,pageSize=size,total=total,totalPages=pages,tabs=tabs,groupMeta=group_metadata(selected,[params["group"]] if params["group"] else []))
    return result, selected, candidates

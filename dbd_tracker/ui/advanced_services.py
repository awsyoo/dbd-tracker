"""Existing analytical capabilities, projected into toolkit-independent reports."""
from dataclasses import dataclass, field
from datetime import datetime
from dbd_tracker import tracker as d
from dbd_tracker.activity_heatmap import build_heatmap, prepare_matches, scale_max, color_for, PERCENT_METRICS
from dbd_tracker.character_stats import build_character_stats
from dbd_tracker.encounter_graph import GraphIndex, bounded_view, layout_graph, period_bounds, edge_width
from dbd_tracker.killer_matchups import analyze_matchups
from dbd_tracker.map_stats import analyze_maps, map_label
from dbd_tracker.personal_stats import build_stats
from dbd_tracker.session_stats import build_sessions


def percent(value):
    return "" if value is None else f"{100 * value:.1f}%"


def number(value, digits=1):
    return "" if value is None else round(value,digits)


@dataclass(frozen=True)
class Report:
    headers: tuple
    rows: tuple
    keys: tuple = ()
    details: dict = field(default_factory=dict)
    note: str = ""
    summary: tuple = ()
    heatmap: tuple = ()
    graph: object = None


class Analytics:
    def __init__(self, services):
        self.s = services
        self.store = services.store

    def L(self, ru,en):
        return ru if self.s.language=="ru" else en

    def labels(self,*pairs):
        return tuple(self.L(*pair) for pair in pairs)

    def title(self, character):
        return d.character_display_name(character,self.s.language)

    def match_details(self, matches):
        return Report(self.labels(("Матч","Match"),("Дата","Date"),("Роль","Role"),("Персонаж","Character"),
                                  ("Карта","Map"),("Исход","Outcome"),("Очки","Score")),
                      tuple(self.s._match(m) for m in matches),tuple(m.id for m in matches))

    def personal(self, days=None, role="", **_):
        report=build_stats(self.store.list_matches(role),days)
        a,b=report.summary.survivor,report.summary.killer
        summary=tuple(zip(self.labels(("Матчи","Matches"),("Побеги","Escapes"),("Убийства","Kills"),
                                      ("3–4 убийства","3–4 kills"),("Серия побегов","Escape streak"),("Серия 3–4K","3–4K streak")),
                          (report.summary.total,percent(a.escape_rate),percent(b.kill_rate),percent(b.three_four_rate),
                           report.best_escape_streak,report.best_kill_streak)))
        rows=tuple((p.full_label,p.summary.total,p.summary.survivor.matches,percent(p.summary.survivor.escape_rate),
                   p.summary.killer.matches,percent(p.summary.killer.kill_rate)) for p in report.trend)
        return Report(self.labels(("Период","Period"),("Матчи","Matches"),("Выживший","Survivor"),("Побеги","Escapes"),
                                  ("Убийца","Killer"),("Убийства","Kills")),rows,
                      note=self.L(f"Без даты: {report.undated} · Полные исходы: {a.known}/{a.matches} и {b.known}/{b.matches}",
                                  f"Undated: {report.undated} · Known outcomes: {a.known}/{a.matches} and {b.known}/{b.matches}"),
                      summary=summary)

    def characters(self, days=None,role="survivor",source="self",query="",**_):
        report=build_character_stats(self.store.perk_observations(),d.CHARACTERS,role,source,days)
        matches={m.id:m for m in self.store.list_matches()}
        rows=[];keys=[];details={}
        for r in sorted(report.rows,key=lambda r:(-r.picks,self.title(r.name).casefold())):
            if query and not any(d.char_key(query) in d.char_key(t) for t in d.history_search_terms(r.name)):
                continue
            keys.append(r.name)
            rows.append((self.title(r.name),r.picks,r.matches,percent(r.share),percent(r.result_rate),
                         number(r.average_score,0),d.local_datetime(r.last)))
            ids=dict.fromkeys(e.match_id for e in r.entries)
            detail=self.match_details([matches[i] for i in ids if i in matches])
            builds=r.builds(role)
            note=self.L("Частые билды","Frequent builds")+": "+("; ".join(
                 f"{', '.join(d.perk_display_name(p,self.s.language) for p in usage.perks if p)} ({usage.confirmed})"
                 for usage in builds.builds[:5]) or self.L("Нет полных билдов","No complete builds"))
            details[r.name]=Report(detail.headers,detail.rows,detail.keys,note=note)
        return Report(self.labels(("Персонаж","Character"),("Выборов","Picks"),("Матчи","Matches"),("Частота","Share"),
                                  ("Результат","Result"),("Очки","Score"),("Последний матч","Last match")),
                      tuple(rows),tuple(keys),details,
                      note=self.L(f"Распознано: {report.known_characters}/{report.catalog_size} · Неизвестных: {report.unknown}",
                                  f"Identified: {report.known_characters}/{report.catalog_size} · Unknown: {report.unknown}"))

    def maps(self,days=None,role="",character="",query="",**_):
        items,total,known=analyze_maps(self.store.list_matches(),role or "all",days,character)
        rows=[];keys=[];details={}
        for r in items:
            label=map_label(r.map_id,self.s.language)
            if query and query.casefold() not in label.casefold():continue
            key=(r.map_id,r.role);keys.append(key)
            rows.append((label,self.s.L(d.ROLES[r.role]),r.stats.matches,r.stats.known,percent(r.rate),
                         number(r.secondary),number(r.stats.avg_score,0)))
            details[key]=self.match_details(r.matches)
        return Report(self.labels(("Карта","Map"),("Роль","Role"),("Матчи","Matches"),("Исходы","Outcomes"),
                                  ("Результат","Result"),("Убийств за матч","Kills per match"),("Очки","Score")),
                      tuple(rows),tuple(keys),details,note=self.L(f"Карта известна: {known}/{total}",f"Known maps: {known}/{total}"))

    def sessions(self,days=None,gap=60,**_):
        report=build_sessions(self.store.list_matches(),gap,days)
        rows=[];details={}
        for r in report.sessions:
            a,b=r.summary.survivor,r.summary.killer
            rows.append((r.start.strftime("%d.%m.%Y %H:%M"),r.end.strftime("%d.%m.%Y %H:%M"),
                         r.summary.total,a.matches,percent(a.escape_rate),b.matches,percent(b.kill_rate)))
            detail=self.match_details(r.matches)
            details[r.id]=Report(detail.headers,detail.rows,detail.keys,note=self.L(
                f"Серии: побеги {r.survivor_streak.best_positive}, 3+K {r.killer_streak.best_positive}",
                f"Streaks: escapes {r.survivor_streak.best_positive}, 3+K {r.killer_streak.best_positive}"))
        return Report(self.labels(("Первый матч","First match"),("Последний матч","Last match"),("Матчи","Matches"),
                                  ("Выживший","Survivor"),("Побеги","Escapes"),("Убийца","Killer"),("Убийства","Kills")),
                      tuple(rows),tuple(r.id for r in report.sessions),details,
                      note=self.L(f"Матчей: {report.total_matches}. Сессии основаны на времени сохранения итогов.",
                                  f"Matches: {report.total_matches}. Sessions use scoreboard save timestamps."))

    def matchups(self,days=None,character="",query="",**_):
        ms,seats=self.store.matchup_history()
        report=analyze_matchups(ms,seats,days,character)
        rows=[];keys=[];details={}
        for r in report.rows:
            name=self.title(r.character)
            if query and not any(d.char_key(query) in d.char_key(t) for t in d.history_search_terms(r.character)):continue
            keys.append(r.character);a=r.personal
            rows.append((name,a.matches,percent(r.share),a.known,a.wins,percent(a.escape_rate),
                         percent(r.team_escape_rate),number(a.avg_score,0)))
            details[r.character]=self.match_details(r.matches)
        return Report(self.labels(("Убийца","Killer"),("Матчи","Matches"),("Частота","Share"),("Исходы","Outcomes"),
                                  ("Побеги","Escapes"),("Мои побеги","My escapes"),("Побеги команды","Team escapes"),
                                  ("Очки","Score")),tuple(rows),tuple(keys),details,
                      note=self.L(f"Убийца известен: {report.identified}/{report.total}",f"Killer identified: {report.identified}/{report.total}"))

    def heatmap(self,days=None,role="",character="",metric="matches",**_):
        start,end=period_bounds(str(days) if days else "all")
        data=build_heatmap(prepare_matches(self.store.list_matches(),d.canonical_character),
                           start=start,end=end,role=role,character=character)
        ceiling=scale_max(data,metric)
        cells=[]
        for row in data.cells:
            output=[]
            for cell in row:
                v=cell.metric(metric)
                value=percent(v.value) if metric in PERCENT_METRICS else str(number(v.value))
                if v.value is None:value=""
                output.append((value,color_for(metric,v,ceiling),v.sample))
            cells.append(tuple(output))
        return Report((),(),note=self.L(f"Матчи: {data.total.total} · Без даты: {data.undated}",
                                         f"Matches: {data.total.total} · Undated: {data.undated}"),
                      heatmap=tuple(cells))

    def graph(self,days=None,query="",minimum=1,focus=None,**_):
        entries,matches=self.store.player_history()
        bounds=period_bounds(str(days) if days else "all")
        graph=GraphIndex(entries,matches).filter(*bounds,minimum=minimum)
        found=graph.search(query)
        if focus not in graph.players:focus=found[0] if query and found else None
        visible=bounded_view(graph,focus=focus)
        pos=layout_graph(visible,graph,focus)
        nodes=tuple((key,graph.players[key].label,*pos[key]) for key in visible.nodes)
        edges=tuple((a,b,edge_width(len(graph.edges[a,b]))) for a,b in visible.edges)
        keys=tuple(found);rows=[];details={}
        for key in keys:
            player=graph.players[key]
            rows.append((player.label,len(graph.neighbors[key]),graph.degree[key],player.matches))
            ids=dict.fromkeys(mid for neighbor,_ in graph.neighbors[key]
                              for mid in graph.edges[tuple(sorted((key,neighbor)))])
            details[key]=self.match_details([matches[i] for i in ids if i in matches])
        return Report(self.labels(("Игрок","Player"),("Связи","Connections"),("Совместные встречи","Shared encounters"),("Матчи","Matches")),
                      tuple(rows),keys,details,note=self.L("Связи показывают только совместное участие в сохранённых матчах.",
                                                          "Edges represent only observed co-occurrences in saved matches."),
                      graph=(nodes,edges,focus))

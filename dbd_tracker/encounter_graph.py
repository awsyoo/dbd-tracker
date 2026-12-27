"""Observed co-occurrence graph. No inference of friendships or parties."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import combinations
import math

from dbd_tracker.player_directory import build_players, nickname_key


def local_day(value):
    try:
        return datetime.fromisoformat(value).astimezone().date()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def period_bounds(preset, today=None, start="", end=""):
    today=today or date.today()
    if preset=="all":return None,None
    if preset=="custom":
        def parse(v):
            if not v.strip():return None
            for fmt in ("%d.%m.%Y","%Y-%m-%d"):
                try:return datetime.strptime(v.strip(),fmt).date()
                except ValueError:pass
            raise ValueError("Invalid date")
        a,b=parse(start),parse(end)
        if a and b and a>b:raise ValueError("Invalid date range")
        return a,b
    days=int(preset)
    if days<1:raise ValueError("Invalid period")
    return today-timedelta(days=days-1),today


def pair(a,b):
    return (a,b) if a<b else (b,a)


@dataclass(frozen=True)
class GraphSlice:
    players: dict
    edges: dict
    neighbors: dict
    degree: dict
    matches: dict

    def search(self, query=""):
        q=nickname_key(query)
        return sorted((k for k,p in self.players.items() if q in nickname_key(p.label)),
                      key=lambda k:(not nickname_key(self.players[k].nick).startswith(q),
                                    -self.degree[k],nickname_key(self.players[k].label),k))


class GraphIndex:
    """Index once per history revision; each match adds at most six edges."""
    def __init__(self,entries,matches):
        players=build_players(entries)  # resolve collisions using ALL history, not the selected period
        self.players={p.key:p for p in players}
        self.matches=matches
        memberships=defaultdict(set)
        self.days={}
        for p in players:
            for e in p.encounters:
                memberships[e.match_id].add(p.key)
                if e.match_id not in self.days:
                    m=matches.get(e.match_id)
                    self.days[e.match_id]=local_day(m.date if m else e.date)
        self.memberships={mid:tuple(sorted(keys)) for mid,keys in memberships.items()}

    def filter(self,start=None,end=None,minimum=1):
        if minimum<1:raise ValueError("Minimum must be positive")
        if start and end and start>end:raise ValueError("Invalid period")
        counts=defaultdict(list);nodes=set();match_ids=set()
        for mid,keys in self.memberships.items():
            day=self.days[mid]
            if (start or end) and (day is None or (start and day<start) or (end and day>end)):continue
            nodes.update(keys);match_ids.add(mid)
            for edge in combinations(keys,2):counts[edge].append(mid)
        edges={k:tuple(sorted(ids,reverse=True)) for k,ids in counts.items() if len(ids)>=minimum}
        if minimum>1:
            nodes={k for edge in edges for k in edge}
        neighbors={k:[] for k in nodes};degree=dict.fromkeys(nodes,0)
        for (a,b),ids in edges.items():
            neighbors[a].append((b,len(ids)));neighbors[b].append((a,len(ids)))
            degree[a]+=len(ids);degree[b]+=len(ids)
        for k,items in neighbors.items():
            items.sort(key=lambda x:(-x[1],nickname_key(self.players[x[0]].label),x[0]))
        return GraphSlice({k:self.players[k] for k in nodes},edges,neighbors,degree,
                          {mid:self.matches.get(mid) for mid in match_ids})


@dataclass(frozen=True)
class VisibleGraph:
    nodes: tuple
    edges: tuple


def bounded_view(graph,focus=None,pinned=(),max_nodes=110,max_edges=400):
    """Bound rendering work; the full graph remains searchable and inspectable."""
    max_nodes=max(1,max_nodes);max_edges=max(0,max_edges)
    included=[]
    def add(k):
        if k in graph.players and k not in included and len(included)<max_nodes:included.append(k)
    if focus in graph.players:add(focus)
    for k in pinned:add(k)
    if focus in graph.players:
        for k,_ in graph.neighbors[focus]:
            if len(included)>=max_nodes:break
            add(k)
    else:
        # Highest weighted degree first; stable tie-breaking.
        for k in graph.search():
            if len(included)>=max_nodes:break
            add(k)
    nodes=set(included)
    preferred=pair(*pinned) if len(pinned)==2 and pinned[0]!=pinned[1] else None
    # Use adjacency rather than scanning every edge in a large history.
    candidates={pair(a,b) for a in nodes for b,_ in graph.neighbors[a] if b in nodes}
    ordered=sorted(candidates,key=lambda e:(e!=preferred,focus not in e,-len(graph.edges[e]),e))
    return VisibleGraph(tuple(included),tuple(ordered[:max_edges]))


def edge_width(count):
    return 1.0+1.15*math.log2(max(1,count))


def layout_graph(visible,graph,focus=None):
    """Deterministic layout for the bounded drawing, not the entire history."""
    import numpy as np
    nodes=visible.nodes
    if not nodes:return {}
    if len(nodes)==1:return {nodes[0]:(0.,0.)}
    if focus in nodes:
        others=[k for k in nodes if k!=focus]
        positions={focus:(0.,0.)};index=0;ring=1
        while index<len(others):
            size=min(len(others)-index,8*ring)
            radius=110+88*(ring-1)
            for j in range(size):
                angle=2*math.pi*j/size-math.pi/2+(ring-1)*.3
                positions[others[index+j]]=(radius*math.cos(angle),radius*math.sin(angle))
            index+=size;ring+=1
        return positions
    # Small vectorized force layout with 38 bounded iterations. No quadratic
    # operations on the complete graph, no animation or permanent worker loop.
    n=len(nodes);angles=np.arange(n)*2.399963229728653;radius=50*np.sqrt(np.arange(n)+1)
    pos=np.column_stack((radius*np.cos(angles),radius*np.sin(angles)))
    idx={k:i for i,k in enumerate(nodes)}
    links=[(idx[a],idx[b],min(3.,1+math.log2(len(graph.edges[a,b]))*.35)) for a,b in visible.edges]
    for step in range(38):
        delta=pos[:,None,:]-pos[None,:,:]
        dist_sq=np.maximum(np.sum(delta*delta,axis=2),25.)
        np.fill_diagonal(dist_sq,np.inf)
        force=np.sum(delta*(6500./dist_sq[:,:,None]),axis=1)-pos*.025
        for a,b,weight in links:
            vec=pos[b]-pos[a];length=max(1.,float(np.linalg.norm(vec)))
            attraction=vec*((length-95.)/length)*.12*weight
            force[a]+=attraction;force[b]-=attraction
        cap=16*(1-step/45)
        lengths=np.maximum(1.,np.linalg.norm(force,axis=1))
        pos+=force*np.minimum(1.,cap/lengths)[:,None]
    pos-=pos.mean(axis=0)
    return {k:tuple(map(float,pos[i])) for i,k in enumerate(nodes)}


@dataclass
class Viewport:
    scale: float=1.0
    x: float=0.0
    y: float=0.0
    def project(self,x,y):return x*self.scale+self.x,y*self.scale+self.y
    def unproject(self,x,y):return (x-self.x)/self.scale,(y-self.y)/self.scale
    def pan(self,dx,dy):self.x+=dx;self.y+=dy
    def zoom(self,x,y,factor):
        wx,wy=self.unproject(x,y)
        self.scale=max(.10,min(6.,self.scale*factor))
        self.x=x-wx*self.scale;self.y=y-wy*self.scale
    def fit(self,positions,width,height):
        if not positions:
            self.scale=1.;self.x=width/2;self.y=height/2;return
        xs,ys=zip(*positions.values());lo,hi=min(xs),max(xs);bot,top=min(ys),max(ys)
        self.scale=max(.10,min(2.4,(max(width-80,20))/max(hi-lo,80),(max(height-80,20))/max(top-bot,80)))
        self.x=width/2-(hi+lo)/2*self.scale;self.y=height/2-(top+bot)/2*self.scale

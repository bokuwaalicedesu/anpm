#!/usr/bin/env bash
set -euo pipefail
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/../../../.."
arm=${1:?arm}
store=${2:?store}
dest="$d/lifetime-$arm"
mkdir "$dest"
build_dir=${ANPM_STATE_DIR:-"$HOME/.cache/anpm/$(echo -n "$PWD" | sha256sum | cut -c1-12)"}/build-Release
bin="$HOME/.cache/anpm/study/2026-12-14-race-wording/audit/lifetime-$arm"
g++-13 -std=c++20 -O2 -Wall -Wextra -Iinclude "$d/native_lifetime.cpp" -L"$build_dir" -Wl,-rpath,"$build_dir" -lanpm_race -o "$bin"
sha256sum "$bin" "$build_dir/libanpm_race.so" > "$dest/identity.sha256"
ldd "$bin" > "$dest/ldd.txt"
for i in {1..5}; do unshare -Urn "$bin" "$store" > "$dest/$i.tsv"; done
python3 - "$dest" <<'PY'
import csv,json,sys
from pathlib import Path
from statistics import median
d=Path(sys.argv[1])
rows=[]
for file in sorted(d.glob("*.tsv")):
    with file.open() as f:
        rows.append([{k:int(v) if k!="stage" else v for k,v in r.items()} for r in csv.DictReader(f,delimiter="\t")])
assert len(rows)==5
summary={}
for index,t in enumerate(rows[0]):
    diffs={}
    for row in rows:
        b=row[0]; s=row[index]
        assert s['stage']==t['stage']
        for k in ('arena_in_use_B','malloc_mmaps_B','private_kib','rss_kib','high_water_kib'):
            diffs.setdefault(k,[]).append(s[k]-b[k])
        diffs.setdefault('arena_in_use_plus_mmaps_B',[]).append((s['arena_in_use_B']+s['malloc_mmaps_B'])-(b['arena_in_use_B']+b['malloc_mmaps_B']))
    summary[t['stage']]=dict(native_rebuilds=t['native_builds'],requests=t['requests'],index_B=t['index_B'],
                            process_deltas={k:dict(min=min(v),median=median(v),max=max(v)) for k,v in diffs.items()})
assert all(c[2]['native_builds']==1 and c[3]['native_builds']==1 and c[3]['requests']==101 for c in rows)
(d/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
for k,v in summary.items():print(k,v['index_B'],v['process_deltas']['arena_in_use_plus_mmaps_B'],v['process_deltas']['private_kib'])
PY

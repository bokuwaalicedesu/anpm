#!/bin/bash
set -eu
: "${W:?set W to isolated study state}" "${V:?set V to study directory}" "${D:?set D to prior study directory}"
(cd "$V/panels" && sha256sum -c frozen.sha256)
unset ANPM_SEMANTIC_MODEL ANPM_SEMANTIC_MODE
for entry in "$V"/training/questions.json "$V"/panels/{language,motion}.json "$D"/evaluation/sealed.json; do
    name=$(basename "$entry" .json)
    for state in store verified; do
        unshare -Urn "$W/paired" "$entry" "$W/$state" - default 11 > "$V/evaluation/$name-$state.json"
    done
done

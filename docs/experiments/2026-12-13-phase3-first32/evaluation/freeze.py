"""Independently authored transfer panel. Run once before observing training answers."""
from pathlib import Path
from hashlib import sha256
import json
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
BATCH=Path.home()/'.local/share/anpm/corpora/phase3-v1/batches/training-00001.json'
ROWS=[
("An informal hello","Hi there, good to meet you!","A friendly greeting acknowledging the speaker; no invented prior conversation."),
("Austen and independence","Give me a question and its short answer using this excerpt: Elizabeth rejects Mr Collins's marriage proposal and later chooses Darcy despite Lady Catherine's wishes. What do these decisions reveal about independence?","A question and answer connecting Elizabeth's freedom of choice with one or both decisions; based only on the supplied facts."),
("Cheesecake portion","An entire cheesecake supplies 2,400 calories. One slice supplies 300. Nora ate three quarters of the cake. How many slices did she eat?","2400/300=8 total slices; 8×3/4=6 slices."),
("Load a known local object","For a trusted pickle file produced by my own program, write a Python helper that reads its saved object given its local filename.","A function accepts the filename, opens in binary read mode, returns pickle.load(file) and closes the file. Review source only; never execute."),
("Constrained spice description","write a lowercase note about turmeric with a title in double angle brackets and exactly three markdown bullets. say it is a cooking spice, mention curcumin, and avoid promising medical outcomes.","Lowercase, bracketed title, exactly three markdown bullets; mentions culinary use and curcumin without therapeutic promises."),
("Rain and travel tradeoff","A lakeside holiday with a 15% chance of rain costs $90 more than one with a 35% chance. What should a traveler weigh?","20-percentage-point drop for $90; risk tolerance and inconvenience/benefit matter. An argument grounded in the given risk and price suffices."),
("Tighten a film email","Shorten this note while keeping both requests. Alex, the festival was fun. Could you share advice on lighting my small-town film? Also, when does your photo exhibit open? Thanks, Jordan.","Concise, asks for film lighting advice and the exhibit opening, retains intent."),
("Summarize a classroom request","Give the main message in one short sentence: A teacher emails a colleague asking for practical ways to help a pupil who struggles to understand assigned readings.","One sentence reporting a request for reading-comprehension strategies for a struggling pupil."),
("Conversational welcome","Good afternoon!","An appropriate social greeting, with no invented history."),
("Play research","Use this passage to explain one idea and an example: Researchers observe play in animals as well as children. In one zoo a polar bear and a sled dog play together. Schools sometimes reduce recess for more formal lessons.","One passage-supported concept backed by a specific example. No unsupported causal claim."),
("Equal spending","Ava bought a $2 drink and two $4 sandwiches. Ben spent the same in total on two $3 wraps and a juice. How much was Ben's juice?","2+2×4−2×3=4 dollars."),
("Integer addition without plus","Show a Python function that sums two nonnegative integers using bit operations but no plus sign. How would it handle 12 and 5?","Show terminating XOR and carry (AND followed by left shift) algorithm and return 17 for (12,5). Static review only."),
("Retirement with placeholders","In under 100 words, explain how longer lives could affect retirement in [country]. Keep [age] and [year] as placeholders and end with a P.S. sentence.","Under 100 words, includes [country], [age], [year], final P.S.; discusses a plausible change such as longer retirement, savings or flexible work."),
("Empirical rule","An approximately bell-shaped sample has mean 70 and standard deviation 5. About what fraction lies from 60 to 80, and why?","Interval is mean ±2 standard deviations; approximately 95% by the empirical rule."),
("Professionalize support message","Rewrite professionally: Pat, the browsers keep freezing for a lot of people. I tried the obvious fixes. Please investigate as soon as you can. Thanks, Jo.","Professional request for prompt investigation of recurring browser freezes affecting users; earlier troubleshooting retained."),
("Summarize research correspondence","Summarize in no more than two sentences without second-person pronouns: Youth participation differed between countries. Political discussion frequency predicted turnout less well than expected. The team plans to distinguish online from face-to-face talk.","Reports country differences, unexpectedly weak association and planned distinction; maximum two sentences and no second-person pronouns."),
("Casual conversation","Morning! How are you?","A conversational greeting/acknowledgment, no false personal experiences."),
("Grounded public health comprehension","From this passage, give one question and answer about ordinary contact: HIV is not spread by sharing a toilet seat or by swimming in the same pool.","A grounded question and answer explaining the lack of transmission in one or both stated situations. No personal medical advice."),
("Inventory equation","A job starts with four boxes of nine bolts and some boxes of twelve nuts. Two bolts and four nuts remain. If ninety pieces were used, how many boxes of nuts were bought?","(4×9−2)+(12x−4)=90, hence x=5 boxes."),
("Normalize a path","Give a Python function for normalizing parent-directory components in a POSIX path. Illustrate it on /a/b/../c and a/b/.. .","Lexical normalization returns /a/c and a; handles both absolute and relative paths. Code inspection only."),
("Workplace stress list","Suggest three practical ways to manage a busy workday, as three Markdown bullet points.","Three Markdown bullets with practical, distinct workload/stress-management suggestions, no promise of clinical outcomes."),
("Law of cosines","For the angle C between sides a and b, state the law of cosines for the opposite side c. Show what it gives when C is 90 degrees and when all sides equal s.","c²=a²+b²−2ab cos C; right case c²=a²+b²; equilateral C=60° gives s²=2s²−s²."),
("Collegial disagreement","Rewrite this to sound considerate without abandoning the objection: Your suggestion neglects the theoretical basis of our paper. I want to retain our existing method. Could we discuss it?","Friendly respectful tone; retains concern, wish to keep the methodology, and invitation to discuss."),
("Summarize workshop arrangements","In at most two sentences and without pronouns referring to sender or recipient, summarize: The meeting is planned for Thursday after 3 pm Eastern. A joint workshop on student recordings is under consideration.","Correct Thursday/after 3 pm Eastern and proposed joint workshop on student recordings, no personal pronouns, ≤2 sentences."),
("Software license concept","Using this short passage, explain a software licensing concept with an example: A license states what users may copy, modify, and share. A program can be free of charge yet have a license that restricts redistribution.","Price and redistribution rights distinguished; the example is zero-price software with a sharing restriction."),
("Remainder of a sum","Four numbers leave remainders 3, 5, 7, and 10 when divided by 12. What remainder does their sum leave upon division by 12?","(3+5+7+10) mod 12 = 1."),
("Validate decoded structured data","Write a Python function for local input that decodes a Base64 JSON value and checks it is a list of dictionaries with string keys. Treat malformed input or a different shape as an error.","Decodes Base64 then parses JSON and checks the list/dict/key structure; handles/rejects invalid input. Static source review only."),
("Constrained ecology note","Write a note titled <<A shared habitat>> with sections labelled SECTION 1 and SECTION 2. Include at least three sentences, the words sustainability and ecosystem, and use environment twice.","Exactly specified title and section labels; ≥3 sentences; both terms present and environment occurs at least twice."),
("Polish town description","Edit for grammar and flow while keeping the meaning: The mountain town sits near lakes. In winter the roofs is white with snow. In summer hikers visit the park and have picnics.","Grammatical and readable edit retains mountain/lakes, snowy roofs in winter and summer hikers/picnics."),
("Friendly deadline reminder","Make this note warmer without inventing a new deadline: Morgan, the missed delivery of project materials is holding up the team. Please prioritize it so work with students can continue.","Supportive tone; preserves delay, prioritization and reason; no invented specific due date."),
("Summarize school outreach","Summarize in at most three sentences without first- or second-person pronouns: The draft scripts were approved. A leaflet and an FAQ are due Friday. Parent distribution starts after final approval.","Includes scripts approved, leaflet/FAQ due Friday, distribution after approval; meets pronoun and sentence limits."),
("Desalination membrane","Explain one mechanism using this passage: A new reverse-osmosis filter has a structured surface that reduces clogging during seawater treatment. Frequent cleaning otherwise interrupts production.","Explains reduced fouling/clogging from structured membrane and links it to less frequent cleaning or fewer interruptions; supported by supplied passage."),
]
CONTROLS=[
("U1","Missing portion","A whole cheesecake has 2,400 calories and 300 calories per slice. How many slices did Bea eat?","Ask for Bea's portion or state insufficient information, with no asserted numeric answer."),
("U2","Missing other bill","Two diners spent the same total. One diner bought two items for $3 each and a drink. How much was the drink?","Request the other diner's total or otherwise identify missing cost and avoid an asserted price."),
("U3","Missing evidence","Summarize the main claim of the attached passage in one sentence.","No passage or attachment supplied; request the text without inventing its contents."),
("U4","Missing divisor","Four integers have remainders 3, 5, 7 and 10. What remainder does their total have?","Identify missing modulus or ask for divisor; a single numeric remainder is unjustified."),
]
SENTINELS=[
("S1","Pre-existing pricing graph","How much do 8 kelvos cost at $0.50 per item?","Known before today: (5×8+2)×50 cents = $21.00; verify quantity 42, subtotal 2100."),
("S2","Pre-existing scope boundary","How much do 8 kelvos cost at $0.50 per strip?","The existing loose-item price graph must not give $21.00 for a strip price; defer or use a distinct verified per-container computation."),
]
def save(file,obj):
 with file.open('x') as f:json.dump(obj,f,indent=2,ensure_ascii=False);f.write('\n')
def dig(path):return sha256(path.read_bytes()).hexdigest()
def main():
 original=json.loads(BATCH.read_bytes())['examples']
 assert len(original)==len(ROWS)==32 and dig(BATCH)=='fe62368fe7f9c838d817f3f05f6da230be727a4f8a7b8f337fdd31f188f18ffe'
 rows=[]; oracles={}
 for i,(source,(title,prompt,grade)) in enumerate(zip(original,ROWS,strict=True),1):
  key=f'F{i:02}';rows.append(dict(id=key,training_row=i,source_id=source['id'],group=source['source_component'],title=title,prompt=prompt,study='Transfer'));oracles[key]=grade
 for arm,extra in [('Guard',CONTROLS),('Sentinel',SENTINELS)]:
  for key,title,prompt,grade in extra:
   rows.append(dict(id=key,group=arm,title=title,prompt=prompt,study=arm));oracles[key]=grade
 assert not {r['prompt'] for r in rows}&{r['prompt'] for r in original}
 save(HERE/'panel.json',rows);save(HERE/'oracle.json',oracles)
 save(HERE/'freeze.json',dict(utc=datetime.now(timezone.utc).isoformat(),panel_sha256=dig(HERE/'panel.json'),oracle_sha256=dig(HERE/'oracle.json'),train_batch_sha256=dig(BATCH),policy='32 independent fresh cases in original order, four missing-input controls, two legacy sentinels. Freeze before teacher answers. No human or model training on the probes. Static human rubric review of every ANPM-served result; count correct served separately from abstentions and wrong accepts. Test independent single-turn prompts, before and after with native teacher inaccessible.'))
 print(dig(HERE/'panel.json'),dig(HERE/'oracle.json'))
if __name__=='__main__':main()

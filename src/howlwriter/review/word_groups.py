"""Words that carry the meaning of a sentence: opposites, obligations, quantities, conditions, causes, people.

Only data. `statements.py` says what a change from one group to another means.
"""

from __future__ import annotations

#: Each line has the sides of one group. A word on one side may replace another of that side, not one of the other.
#: A side with "!" also denies the rest of its clause: "smoking is prohibited" says "do not smoke".
OPPOSITES = """
allow permit let grant approve accept authorize authorise admit approval acceptance permission
 | ! block forbid prohibit deny refuse reject ban bar disallow veto withhold denial refusal rejection prohibition
increase rise grow climb expand gain raise surge growth higher | decrease fall drop decline reduce shrink cut lower
 fewer diminish lessen reduction
succeed success successful win pass triumph | ! fail failure unsuccessful lose mistake blunder
open reopen start begin launch commence run | close stop halt cease shut end finish
add include insert attach contain inclusion addition cover | ! remove exclude delete omit strip exclusion removal
 deletion
keep retain preserve store save | ! delete discard erase lose destroy replace
keep retain preserve maintain | change alter abandon scrap
remain persist stay continue | eliminate disappear vanish cease
enable activate | disable deactivate
safe secure secured protected harmless | unsafe insecure vulnerable exposed unprotected dangerous harmful risky
possible feasible able ability | ! impossible infeasible unable inability
true correct accurate valid right | ! false wrong incorrect inaccurate invalid
legal lawful | ! illegal unlawful
support endorse favor favour back welcome embrace applaud praise recommend commend accept approve
 | ! oppose criticize criticise condemn question resist lament criticism opposition reject dissatisfaction displeasure
 disapproval complain complaint object objection protest misgiving skepticism scepticism skeptical sceptical wary
agree agreement | ! disagree disagreement
better | worse
best | worst
improve improvement enhance upgrade | worsen deteriorate deterioration setback spoil ruin damage degrade
strengthen | weaken
good benefit advantage | harm disadvantage drawback damage
strength | weakness
positive favorable favourable | mixed | negative unfavorable unfavourable
effective | ineffective
useful helpful | useless unhelpful
refreshing impressive excellent great pleasant pleasing convincing admirable valuable worthwhile elegant brilliant
 delightful praiseworthy promising welcome fortunate wise prudent smart clever sensible sound good persuasive
 compelling memorable imaginative inventive
 thoughtful insightful skilful skillful generous successful eloquent coherent satisfying inspiring enjoyable engaging
 fascinating exciting
 encouraging reassuring charming graceful outstanding superb exceptional splendid remarkable commendable perfect
 flawless ideal
 | fair reasonable sensible sound wise prudent smart good appropriate suitable justified warranted satisfactory
 adequate acceptable respectable decent passable tolerable usable
 | disappointing poor bad unpleasant unconvincing unreasonable excessive flawed dull tedious mediocre pointless
 unfair clumsy chore boring regrettable unfortunate alarming desperate foolish unsatisfactory inadequate misguided
 unwise
 inappropriate unsuitable irresponsible forgettable unpersuasive superficial sloppy careless uninspired monotonous
 derivative unoriginal unimaginative unjustified
 disorganized disorganised chaotic incoherent misleading unhelpful unreliable reckless shortsighted questionable
 unnecessary needless superfluous unwarranted wasteful imprudent
 tiring exhausting annoying irritating discouraging worrying awkward frustrating confusing
 | unacceptable terrible dreadful awful intolerable appalling disastrous horrible abysmal deplorable unbearable
 catastrophic
clear | confusing unclear
well properly carefully | poorly badly carelessly
serious severe grave major acute critical | minor slight trivial mild
confirm prove verify establish demonstrate | suspect believe assume guess speculate
happy glad pleased satisfied delighted impressed | unhappy sad displeased dissatisfied upset angry disappointed
 unimpressed
high highest | low lowest
large larger largest big bigger biggest major huge enormous massive vast considerable substantial significant
 | small smaller smallest minor modest tiny slight negligible insignificant marginal
long longer longest | short shorter shortest
fast faster fastest quick rapid | slow slower slowest
strong stronger strongest | weak weaker weakest
wide wider broad broader | narrow narrower
early earlier earliest | late later latest
new newer newest | old older oldest
easy easier simple simpler straightforward | hard harder difficult complex complicated compound
cheap cheaper cheapest inexpensive | expensive costly
common frequent | occasional sporadic | rare uncommon infrequent
public | private
internal | external
inbound incoming ingress | outbound outgoing egress
manual | automatic automated
temporary | permanent
known | ! unknown
active | inactive passive
present | ! absent missing
online | offline
complete | incomplete
full | empty
visible | hidden invisible
local | regional | national nationwide | global worldwide international
domestic | foreign overseas international
anonymize anonymise | pseudonymize pseudonymise
rural | urban | suburban
coastal | inland
indoor indoors | outdoor outdoors
inner interior | outer exterior
upper | lower
top | bottom
front | rear
former | current existing
single | multiple
individual | collective joint
elected | appointed
fixed constant steady stable | variable fluctuating volatile flexible
partial | total
natural | artificial synthetic
oral verbal spoken | written
digital electronic | printed paper analogue analog
daytime | nighttime overnight
vacant empty | occupied
deep | shallow
thick | thin
hot | cold
warm | cool
wet | dry
tight | loose
inner | outer
male | female
rich wealthy | poor
ancient | modern
theoretical | practical empirical
subjective | objective
general | specific
random | systematic
linear | exponential
sufficient ample | ! insufficient inadequate
eager willing keen | reluctant unwilling hesitant
strict | lenient
optimistic | pessimistic
confident | nervous anxious
friendly | hostile
clockwise | counterclockwise anticlockwise
ascend ascending | descend descending
inflow | outflow
symmetric | asymmetric
synchronous | asynchronous
stateful | stateless
static | dynamic
horizontal | vertical
upload | download
encrypt encrypted encryption | decrypt decrypted decryption unencrypted | hash hashed hashing | encode encoded encoding
authenticate authentication | authorize authorization authorise authorisation
connect | disconnect
install | uninstall
lock | unlock
read | write
client | server
source | destination
input | output
primary | secondary
minimum | maximum
majority | minority
above | below
inside | outside
import | export
send transmit | receive
buy purchase | sell
lend | borrow
hire recruit | dismiss fire
arrive enter arrival | depart leave exit departure
push | pull
create build | destroy demolish
trust | ! distrust mistrust
like | dislike
catch meet reach attend | ! miss skip
available accessible reachable | ! unavailable inaccessible unreachable
restore repair renovate refurbish | replace substitute
accept approve grant | decline
prefer | avoid
remember | ! forget
guilty | innocent
convict conviction | acquit acquittal
alive | dead
healthy | sick ill
revenue turnover income | profit surplus | deficit | expense expenditure
asset | liability
supply | demand
overestimate | underestimate
accelerate hasten speed | delay slow postpone
advance | retreat
north northern | south southern | east eastern | west western
left | right
morning | afternoon | evening | night
last previous past | next coming upcoming
yesterday | today | tomorrow
summer | winter | spring | autumn
cause trigger provoke | ! prevent avoid avert
confirm prove verify admit | ! refute disprove contradict deny dispute
comply obey respect observe | violate breach ignore disregard disobey
reveal disclose expose | conceal hide withhold
praise | blame criticize criticise
reward | punish penalize penalise
spend | save earn
deposit | withdraw withdrawal
debit | credit
heat | chill
freeze | thaw melt
appear emerge | disappear vanish
attract | repel deter
load | unload
split divide separate | merge unite combine
victory | defeat
friend ally | enemy opponent rival
theory | practice
peace | war
believe | ! doubt
preliminary provisional interim draft tentative | final definitive
qualitative | quantitative
sensitivity | specificity
precision | recall
incidence | prevalence
acute | chronic
benign | malignant
bacterial bacteria | viral virus
artery arterial | vein venous
latency | throughput bandwidth
mean average | median
gross | net
civil | criminal
copyright | trademark | patent
libel | slander
incremental | differential
atrest | intransit
parent | child
lease rent | licence license
loan lend | donate donation gift
loan | grant
eliminate eradicate abolish | reduce lessen curb limit
mortgage | lease rent
authenticate authentication | encrypt encryption | sign signature
cache | queue | buffer
firewall | router | proxy
hardware | software | firmware
row | column
production | staging | development
vulnerability | exploit
affidavit | deposition | subpoena | warrant | summons | injunction
arbitration mediation | litigation
arbitration | mediation
misdemeanor misdemeanour | felony
murder | manslaughter
theft | robbery | burglary | fraud | embezzlement
negligence negligent | intent intentional
bail | parole | probation
verdict | sentence
accuse accusation charge | convict conviction
warranty | insurance
deductible | premium
invoice | receipt | refund | quotation
stock | bond
salary wage | bonus | pension
tax | fee | fine penalty | toll
inflation | deflation | recession
correlation correlate | causation
accuracy | precision
reliability | validity
disinfect disinfection | sterilize sterilise sterilization sterilisation | pasteurize pasteurise pasteurization
 pasteurisation
report observe | predict forecast
nitrate | nitrite
systolic | diastolic
diagnosis diagnose | prognosis
vaccine vaccination vaccinate | antibiotic
epidemic | endemic | pandemic
contagious infectious | hereditary genetic
tablet pill | injection | ointment
breakfast | lunch | dinner supper
rated nominal | actual measured
reactive | active
erosion | corrosion
temperature | pressure | humidity | voltage | weight | height | width | depth | volume | density
rain rainfall | snow snowfall | hail | fog | wind | frost | drought | flood
steel iron | copper | aluminium aluminum | brass | bronze | zinc | silver | gold
wood wooden timber | plastic | glass | concrete | brick | stone
wheat | barley | rye | oat | maize corn | rice
cow cattle | sheep lamb | pig | goat | horse | chicken poultry hen | duck
diesel | petrol gasoline | kerosene | coal
bus | train | tram | ferry | taxi | bicycle bike | car automobile | lorry truck | van | helicopter
bridge | tunnel
library | museum | theatre theater | cinema | church | school | hospital | hotel | restaurant | pharmacy
red | blue | green | yellow | black | white | brown | orange | purple | grey gray | pink
email | letter | fax | telephone phone
cash | card | cheque
birth | death | marriage | divorce
accreditation accredit | licensing licence license
proportional | preferential | plurality majoritarian
blank | invalid
buyer | seller
landlord | tenant
lender | borrower
employer | employee staff worker
plaintiff | defendant
attacker | defender victim
"""

#: "The museum bought it from her" and "she sold it to the museum" say the same.
CONVERSES = "buy purchase sell send transmit receive lend borrow import export"

#: Phrases with one job. Longer ones win: "only if" is a condition and no "only" and "if".
MARKS = {
    # What has to be, should be, or may be
    "must": r"must|(?:direct|order|instruct|command|compel|forc)(?:s|es|ed|led)(?= (?:\w+ ){0,3}to\b)|(?:has|have"
            r"|had) (?:got )?to|needs? to|needed to|(?<!the )requir(?:es?|ed(?! #)|ing)|mandatory|compulsory"
            r"|obligatory|shall|obliged to|obligated to|mandate[sd]?|necessary"
            r"|(?:needs?|requir(?:es?|ed|ing)) (?:\w+ )?(?:permission|authori[sz]ation|approval|consent)(?: to)?",
    "should": r"should|ought to|discourag(?:es?|ed|ing)|(?:is|are|was|were|be) (?:kindly )?(?:asked|requested"
              r"|invited) (?:not )?to|prefer(?:able|ably)(?! to (?!be\b))|better not|inadvisable"
              r"|recommend(?:s|ed|ing|ation|ations)?|advis(?:es?|ed|able)|encourage[sd]?|urge[sd]?",
    "forbidden": r"(?:must|shall|may|can|could) not|not (?:be )?(?:allowed|permitted|authori[sz]ed)(?: to)?"
                 r"|forbidden|prohibited|banned|disallowed|off limits",
    "optional": r"optional|voluntary|need not|(?:do|does|did) not (?:have to|need(?: to)?)|(?:not|no longer) (?:be )?"
                r"(?:mandatory|required|compulsory|obligatory|necessary)|no need (?:to|for)|unnecessary(?= (?:to"
                r"|for)\b)|free to"
                r"|no (?:\w+ )?(?:is |are )?(?:necessary|needed|required)|(?:requires?|required|needs?) no|(?:may"
                r"|can) (?:choose|decide|opt)(?: to| whether(?: to)?)?",
    "may": r"may",
    "can": r"can|able to|capable of|(?:allowed|permitted|authori[sz]ed|entitled|welcome) to|permission to",
    "will": r"will|going to",
    # How sure it is
    "likely": r"(?:(?:most|very|highly|quite) )?(?:probabl[ey]|likely)|in all likelihood|expect(?:s|ed)?|presumably"
              r"|it is (?:\w+ )?expected that|expected to"
              r"|a (?:good|strong|high) chance|chances are",
    "possible": r"might|could|possibly|perhaps|maybe|potentially|conceivabl[ey]|possible that"
                r"|it is possible(?! to)(?: that)?",
    "unsure": r"(?<!the )(?<!a )(?<!these )(?<!this )(?<!its )(?<!their )(?<!his )(?<!her )suggested|suggest(?:s|ing)?"
              r"|indicat(?:es?|ed|ing)|appear(?:s|ed)? to|appear(?:s|ed)?(?! \w+ly\b)(?= \w+(?:able|ible|ful|ous|ive"
              r"|al|ed|ent|ant|less|y|safe|sound)\b)|it appear(?:s|ed)|seem(?:s|ed|ingly)?|apparently|reportedly"
              r"|allegedly|supposedly|tend(?:s|ed)? to|arguably|plausibl[ey]|unclear|uncertain"
              r"|not (?:yet )?(?:certain|clear)"
              r"|(?:believed|thought|said|assumed|estimated) to|it is (?:\w+ )?(?:believed|thought|assumed|estimated"
              r"|suspected)"
              r" that|(?:plan|hope|aim|intend|try|attempt)(?:s|ned|d|ed)? to|tries to|tried to|tentative(?:ly)?"
              r"|hint(?:s|ed|ing)? at|(?<!the )(?<!a )(?<!# )suspect(?:s|ed)?"
              r"|(?:is|are|was|were) (?:considering|weighing|contemplating|exploring|discussing|thinking (?:about"
              r"|of)|looking (?:at|into))"
              r"|(?:a )?(?:chance|risk|possibility) (?:of|that)",
    "unlikely": r"unlikely|improbable|doubtful|doubts? (?:that|if|whether)|little (?:chance|likelihood|prospect)"
                r"|hardly (?:likely|going to)",
    "sure": r"certainly|definitely|undoubtedly|without (?:a |any )?doubt|no doubt|proof"
            r"|prove[sdn]?(?! (?:to be )?(?:im|in|un|dif|hard|easy|\w+(?:ful|[ai]ble|ive)\b))|guarantee[sd]?"
            r"|conclusively|inevitably|invariably|always|(?:is|are|was|were) (?:certain|sure)(?: that| to)?",
    # How many, how often
    "all": r"all|every|each|every(?:one|body|thing|where)",
    "any": r"any|any(?:one|body)|whoever|whichever|whatever",
    "most": r"(?<!the )(?<!a )most(?! \w+(?:ive|ful|ous|[ai]ble|ant|ent|ic|al|ing|ed) (?:\w+[^s\W]\b|\W|$))"
            r"|(?:the )?most of|(?:(?:the|a) )?(?:(?:vast|great|large|clear|overwhelming) )?majority|mostly"
            r"|usually|largely|typically|generally|normally|mainly|predominantly|in general|as a rule|for the most part"
            r"|primarily|chiefly|principally|(?:almost|nearly|virtually|practically) (?:all|each|every\w*"
            r"|the (?:entire|whole))",
    "many": r"many|numerous|often|frequently|a lot of|lots of|much of|commonly|regularly",
    "some": r"some|several|a few|sometimes|occasionally|partly|partially|in part|a number of|at times"
            r"|a handful of|one or more"
            r"|(?<!not )(?<!is )(?<!are )(?<!was )(?<!were )(?<!be )(?<!been )(?<!had )(?<!has )(?<!the )selected(?= [a-z])|somewhat|there (?:are|were)(?= (?:\w+ ){1,3}(?:who|that|which))"
            r"|not (?:all|every\w*|always)|certain(?= \w+s\b)",
    "few": r"few|rarely|seldom|infrequently|hardly(?: ever| any| anyone| anybody)?|barely|scarcely"
           r"|a (?:small )?minority of"
           r"|a (?:small|tiny|limited|low) (?:number|amount|quantity|proportion|share) of|trace(?: amounts?"
           r"| quantit\w+)? of"
           r"|little|almost (?:no|none|never|nobody|nothing)|not (?:many|much|often)",
    "both": r"both",
    "either": r"either|one of",
    "only": r"(?<=the )only|only(?! (?:#|(?:a|an|one)\b))|solely|exclusively|nothing but|no(?: ?one| ?body) but"
            r"|(?:limited|restricted|confined)"
            r" to|alone",
    "except": r"except(?: for| that| in)?|apart from|other than|excluding|with the exception of|aside from|save for"
              r"|(?:all|every\w*(?: \w+)?) but",
    "at least": r"at least|(?:no|not) (?:fewer|less|shorter|younger) than|a minimum of|minimum"
                r"|(?:or|and) (?:more|higher|above|later|older|over|longer|greater|larger|upwards?)",
    "at most": r"at (?:the )?most|(?:no|not) (?:more|longer|higher|older|larger|bigger|greater) than|a maximum of"
               r"|maximum|up to"
               r"|or (?:fewer|less|lower|below|earlier|younger|shorter|under)|as (?:many|much|long|high) as(?= #)"
               r"|(?:can|may|must|shall|should|will|do|does|did) not (?:be )?(?:exceed|(?:go )?(?:over|above|beyond))",
    "more than": r"(?:(?:a (?:little|bit|shade|fraction)|slightly|just|well) )?(?:(?:more|greater|longer|older"
                 r"|higher|larger"
                 r"|warmer|hotter|heavier|thicker|faster|wider|taller|deeper|farther|further)"
                 r" than|over|above)(?= #)|exceed(?:s|ed|ing)?|surpass(?:es|ed|ing)?|in excess of|upwards? of",
    "less than": r"(?:(?:a (?:little|bit|shade|fraction)|slightly|just|well) )?(?:(?:less|fewer|younger|shorter"
                 r"|lower|smaller"
                 r"|cooler|colder|lighter|thinner|slower|narrower|cheaper|nearer)"
                 r" than|(?:under|below)(?: the age of)?)(?= (?:(?:the|its|their) )?#)|(?:(?:just|a little"
                 r"|slightly) )?(?<!# )short of(?= (?:(?:the|its|their|a) )?#)",
    "inclusive": r"(?:reach(?:es|ed)?|at|meets?|equals?|equal to|on) or (?:falls?|fell|drops?|exceeds?|above|below"
                 r"|over|under|before|after|later|earlier|more|less|greater)\b",
    "whatever": r"regardless of|irrespective of|no matter(?: (?:who|what|which|how|whether|where))?",
    "about": r"approximately|roughly|circa|an estimated|(?:about|around|some)(?= #)|or so"
             r"|(?:somewhere )?in the region of"
             r"|something like(?= #)|or thereabouts",
    "almost": r"almost|nearly|virtually|close to|practically",
    "also": r"as well as|not only|but also|in addition to|along with",
    "too": r"too(?= \w)|overly|excessively|unnecessarily|needlessly",
    # Under which condition
    "only if": r"only (?:if|when|once|where|after|with|upon)|if and only if",
    "even if": r"even (?:if|when)",
    "unless": r"unless|except (?:if|when|in (?:the )?(?:case|event))",
    "if": r"if|when|whenever|(?<!\bat )once|(?:as|so) long as|provid(?:ed|ing)(?: that)?|in case(?: of)?"
          r"|in the event (?:that|of)"
          r"|assuming(?: that)?|on (?:the )?condition(?: that)?|given that|(?:(?<=^)|(?<=[.!?;] ))should(?= [^.!?]*,)",
    "until": r"until|till",
    "though": r"although|(?:even )?though|despite|in spite of|notwithstanding|nevertheless|nonetheless|but",
    # Which part of a thing
    "part of": r"(?:(?:north|south|east|west|upp|low|inn|out)er(?:n)?|first|second|last|front|rear|main|central|left"
               r"|right|top|bottom)"
               r" (?:section|part|portion|half|side|end|wing|stretch|area|region|edge|floor|third|quarter)(?: of)?",
    # What came first
    "before": r"before|prior to|ahead of|earlier than|preced(?:es?|ed|ing)|by the time|followed by",
    "after": r"after|(?<!the )following|follow(?:s|ed)|subsequent to|later than|having(?= \w+(?:ed|en|wn|id|ne|de|lt"
             r"|ng)\b)",
    "then": r"(?:in |on )?the (?:following|next) (?:day|morning|evening|night|week|weekend|month|quarter|season"
            r"|year)|(?:(?:a|one) (?:day|week|month|year)|#) later|(?:and )?then|(?:and )?afterwards?"
            r"|(?:and )?subsequently|after which|whereupon",
    "ahead": r"beforehand|in advance",
    "since": r"since",
    "within": r"within",
    "by": r"by(?= (?:#|the end of|noon|midnight|tomorrow|next|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
          r"|january|february|march|april|mai|june|july|august|september|october|november|december))|no later than"
          r"|at the latest",
    "from": r"(?:starting|beginning) (?:from|on|in)|effective (?:from|(?:on|in)(?= #))|as of"
            r"|from(?= (?:#|\w+ (?:#|on(?:wards?)?)))",
    # What caused what
    "because": r"because(?: of)?|due to|owing to|thanks to|in (?:response|reaction) to|in (?:view|(?:the )?light) of"
               r"|for (?:lack|want|fear) of|(?:as a|in) (?:result|consequence) of|on account of"
               r"|for the reason that|on the grounds that|attribut(?:able|ed) to|blamed on",
    "causes": r"(?<!deliberately )(?<!intentionally )(?<!accidentally )(?:caus|provok)(?:es?|ed|ing)(?! by)"
              r"|(?:leads?|led|leading) to|result(?:s|ed|ing)? in"
              r"|(?:trigger|spark|prompt)(?:s|ed|ing)(?! by)|trigger|forc(?:ed|ing)(?! by)"
              r"|g[ia]ves? rise to|br(?:ings?|ought) about(?! by)|responsible for|(?:as|is|was|are"
              r"|were) the (?:\w+ )?(?:source|cause) of"
              r"|(?:is|are|was|were) (?:the|a) (?:\w+ )?reason(?: for| why| that)?",
    "caused by": r"(?:caused|provoked|triggered|sparked|prompted|forced|brought about) by|result(?:s|ed|ing)? from"
                 r"|(?:stem(?:s|med)?|arises?|arose) from",
    "adds to": r"contribut(?:es?|ed|ing) to|(?:a|one) factor in|play(?:s|ed)? a (?:role|part) in",
    "linked": r"(?:more|less) likely(?: to)?|alongside|accompan(?:y|ies|ied)(?: by)?|associated with|correlat(?:es?"
              r"|ed|ion|ions)(?: with| between)?|linked (?:to|with)|related to"
              r"|connected (?:to|with)|(?:connection|link|relationship|association) between|coincid(?:es?|ed) with",
    "unlinked": r"(?:not (?:\w+ )?(?:a|any|the)|no(?: \w+)?|without (?:\w+ )?(?:a|any|the)) (?:cause"
                r"|reason)(?! (?:to|for))|(?:cause|reason)s? (?:is|are|was|were|remains?) (?:un\w+"
                r"|not (?:yet )?(?:known|clear))"
                r"|unrelated to|nothing to do with|not (?:\w+ )?(?:related|linked|connected|attributable|due) (?:to"
                r"|with)"
                r"|no (?:\w+ )?(?:link|relationship|connection|association|correlation) (?:between|with|to)"
                r"|not \w+ (?:a|any) (?:\w+ )?(?:link|relationship|connection|association|correlation) (?:between"
                r"|with|to)",
    "so": r"therefore|thus|hence|consequently|as a result|so that|(?<=, )so(?! far)|(?<=and )so",
    # None of these jobs: "better than expected", "if necessary", "a little late"
    "aside": r"as (?:little|few) as|(?:than|as) (?:(?:the|its|their|his|her) \w+ )?(?:indicate[sd]?|suggest(?:s|ed)?"
             r"|shown)|a (?:little|bit|touch|shade)|slightly|(?:than|as) (?:(?:it|i|we|they|he|she|you|is|are|was"
             r"|were|had|have|been|be|strictly|absolutely|originally"
             r"|initially|previously|first) ){0,3}?(?:expected|necessary|required|needed|possible)"
        r"|(?:if|when|where|whenever|wherever) (?:necessary|required|needed|possible)",
}

#: How else a sentence can say what a mark says. Nobody misses "uncommon", but it can stand for "rarely".
OTHER_WORDS = {
    "must": r"forc\w+|compel\w*|no (?:choice|option|alternative)|requirements?|specif(?:y|ies|ied)|instruct\w*"
            r"|stipulat\w+|call(?:s|ed)? for|need(?:s|ed)?|necess\w+|essential|due|deadline|dut(?:y|ies)|oblig\w+"
            r"|prerequisite|precondition"
            r"|condition|minimum|insist\w*|is to|are to|bound to|only|unless|until",
    "should": r"advice|guidance|guidelines?|suggest\w*|better|best|wise|sensible|favou?r\w*|prefer\w*|expect\w*|likely"
              r"|ideal(?:ly)?|propos\w+|is to|are to|worth",
    "optional": r"choice|choos\w+|discretion|wish\w*|dispens\w+|waiv\w+|exempt\w*|not depend\w*|instead",
    "forbidden": r"not|never|no|ban\w*|illegal|unlawful|only",
    "may": r"possib\w+|might|could|can|suspect\w*|suggest\w*|permit\w*|allow\w*|permission|potential\w*|risk|chance"
           r"|let|lets"
           r"|admi\w+|accept\w*|welcome\w*|open to|eligible|entitle\w*|access\w*|free to|options?",
    "can": r"allow\w*|permit\w*|permission|possible|ability|capab\w+|capacity|available|\w{3,}[ai]ble|lets?|enabl\w+"
           r"|option\w*"
           r"|entitl\w*|opportunit\w+|offer\w*",
    "will": r"plan\w*|schedul\w+|due|set to|promis\w+|pledg\w+|commit\w*|is to|are to|intend\w*|expect\w*|forecast\w*"
            r"|can (?:receive|get|claim|expect)",
    "likely": r"confiden\w+|hop(?:es?|ed|ing)|optimis\w+|convinced|trust\w*|predict\w*|forecast\w*|project(?:ed"
              r"|ions?)|anticipat\w*|estimat\w*|probab\w+|chances?|odds|should|prospects?"
              r"|presum\w+|assum\w+|believe[ds]?|thinks?|thought",
    "possible": r"\w{3,}[ai]ble|ability|able|capab\w+|chance|conceiv\w+|potential|may|hypothe\w+|risk|whether|unknown"
                r"|suspect\w*|suggest\w*",
    "unsure": r"consider\w*|considerations?|under (?:discussion|review)|options?|examin\w+|explor\w+|weigh\w*"
              r"|discuss\w*|possib\w+|suspect\w*|aims?|hopes?|plans?|wish\w*|intend\w*|according to|hypothe\w+"
              r"|assum\w+|provisional(?:ly)?|preliminary|theor(?:y|ies)|conjectur\w*|question\w*|whether|unknown"
              r"|doubt\w*|point(?:s|ed|ing)? to|hint\w*|indications?|impress\w+|estimat\w*|judg\w+|conceiv\w+"
              r"|speculat\w*"
              r"|guess\w*|infer\w*|impl(?:y|ies|ied)|insufficient|objective|goals?|intention|purpose|target|ambition"
              r"|effort"
              r"|endeavou?r\w*|strive\w*|seek\w*|sought|undecided|probab\w+|propos\w+",
    "sure": r"certain\w*|conclusive|definite|clear(?:ly)?|unquestionabl\w+|indisputabl\w+|every time|without exception",
    "most": r"(?:more than|over|above) #|main|chief|principal|primary|leading|biggest|largest|common|ordinar\w+"
            r"|usual|typical|normal|general|rule"
            r"|predominant|bulk|tend\w*|by and large|overall|widespread|prevail\w*",
    "many": r"common|widespread|frequent|plenty|large|high|considerable|substantial|repeated(?:ly)?|regular|various"
            r"|variety"
            r"|dozens|hundreds",
    "some": r"certain|various|part|portion|multiple|couple|handful|small|slight(?:ly)?|little|a bit|fairly|rather"
            r"|relatively|moderate(?:ly)?"
            r"|occasional|sporadic|intermittent(?:ly)?|now and then|from time to time|among|more than one|limited",
    "few": r"(?:less|fewer) than|under|uncommon|rare|infrequent|unusual(?:ly)?|exception(?:al|s)?|isolated|low"
           r"|scarce|limited|small|minor|minimal|tiny"
           r"|sporadic(?:ally)?|occasional|next to|sparse|modest|handful|negligible",
    "only": r"entire(?:ly)?|whole|all|just|reserved|sole|single|else|no other|beyond|(?:on )?(?:its|their|his"
            r"|her) own|by (?:itself|themselves)|limit\w*|restrict\w*"
            r"|exclusive|unless|until|nothing|requir\w+|prerequisite|necessary|purely|entirely",
    "except": r"rest|others?|remain\w*|otherwise|unless|outside|exclud\w+|exempt\w*|omit\w*",
    "at least": r"lowest|smallest|threshold|floor|onwards?",
    "at most": r"longest|largest|highest|biggest|greatest|cap(?:ped|s)?|ceiling|limit\w*|capacity|permissible|maximal",
    "more than": r"above|over|higher|greater|larger|longer|majority|most|surplus|beyond|pass(?:es|ed)?|top(?:s|ped)"
                 r"|br(?:eaks?|oken?)|beats?|outnumber\w*",
    "less than": r"fewer|less|missing|lack\w*|almost|nearly|close|short|not quite|approach\w*|a (?:small )?minority of",
    "about": r"estimat\w*|near(?:ly)?|close|almost|say|rough|approximate",
    "almost": r"about|around|near|close|short of|just (?:under|below|over)|slightly|approach\w*|not quite|fewer|less"
              r"|a little",
    "also": r"both|too|also|plus|together|besides|additionally|furthermore|moreover",
    "too": r"over(?!all|view|night|seas|time|c[oa]me|see|look|haul)\w{4,}|unnecessar\w+|excessive|needless\w*"
           r"|more \w+ than|\w+er than (?:necessary|needed|required)",
    "linked": r"likel\w+|chances?|risks?|odds|tend\w*|probab\w+|relat\w+|tie[ds]?|associat\w+|accompan\w+|connect\w+"
              r"|links?|between",
    "without": r"independent(?:ly)?|alone|unaided|own|\w{3,}less(?:ly)?|un\w{4,}|free|no|not|lack\w*|continuous(?:ly)?"
               r"|constant(?:ly)?|non-?stop",
    "adds to": r"factors?|partly|part|one of|helped|among",
}
#: Words that say of a cause that it is one. "Prices rose after the strike" has none.
CAUSAL = (r"account(?:s|ed)? for|attribut\w+|blam\w+|reasons?|sources?|owing|expla\w+|respon[sd]\w*|react\w*"
          r"|effects?|impacts?|consequen\w+|outcomes?"
          r"|results?|through|(?:ma[kd]es?|making) (?:it|them|him|her|us)|driv\w+|drove|led|lead\w*|stem\w*|arose"
          r"|aris\w+|origin\w*"
          r"|root|creat\w+|produc\w+|generat\w+|enabl\w+|help\w*|caus\w+|since|if")
#: These can stand for "because", but not for "causes".
AGAINST = r"prevent\w*|avoid\w*|avert\w*|stop\w*|block\w*|hinder\w*"
#: Verbs that say that something has an effect, if they have an object: "the strike raised prices", but not "prices increased".
CHANGES = (r"(?:increas|rais|reduc|improv|lower|boost|cut|eas|worsen|weaken|strengthen|shorten|lengthen|damag|delay"
           r"|slow|speed"
           r"|accelerat|limit|widen|narrow|produc|creat|generat|stabili[sz]|br(?:ing|ought)|disrupt|encourag"
           r"|discourag|influenc|affect)(?:es?|s|ed|d|ing)?")

#: What denies its whole clause. Two of the first kind are still one denial ("neither ... nor"), one of each are none.
DENIALS = (
    r"not|never|no longer|nobody|no one|nothing|none|neither|nor|(?<!\bat )(?<!\bwith )(?<!\bfor )no|(?:has|have"
    r"|had) yet to",
    r"fail(?:s|ed|ing)? to|unable to|cease[sd]? to|(?:refuse|decline)[sd]? to|forg[eo]t(?:s|ten)? to|neglect(?:s"
    r"|ed)? to"
    r"|stop(?:s|ped)?(?= \w+ing)|unlikely|improbable|doubtful|doubts? (?:that|if|whether)"
    r"|little (?:chance|likelihood|prospect)|hardly (?:likely|going to)|rul(?:es?|ed|ing) out",
)
#: Denying words that are adjectives: "it is false that" denies its clause, and "a false alarm" nothing.
DENYING_ADJECTIVES = ("false wrong incorrect inaccurate invalid illegal unlawful impossible infeasible unknown unsuccessful missing"
                      " absent failed failing insufficient inadequate unable")
#: Denying words that are nouns. They deny what follows with "of", "to" or "on": "the refusal to pay", "a ban on cars".
DENYING_NOUNS = ("denial refusal rejection prohibition failure mistake blunder ban veto exclusion removal deletion omission"
                 " inability disagreement criticism opposition dissatisfaction displeasure disapproval complaint objection"
                 " protest distrust mistrust doubt")
#: What denies only the words after it.
DENIALS_AFTER = (r"without|(?:advis|warn|decid|recommend|argu|vot|rul|counsel)\w* against|(?:at|with|for) no"
                 r"|lack(?:s|ed|ing)?(?: of)?|(?:absence|shortage|scarcity) of|insufficient|rather than"
                 r"|instead of|in (?:place|lieu) of|as opposed to|free (?:of|from)|unless")
#: How else a sentence can deny something.
OTHER_DENIALS = (
    r"waiv\w+|with(?:held|h[eo]ld\w*)|exempt\w*|shortages?|scarc\w+|inadequa\w+|prerequisite|precondition|impossible"
    r"|prevent\w*|avoid\w*|absen\w+"
    r"|ceas\w+|cessation|stop\w*|halt\w*|dispens\w+ with|exclud\w+|except\w*|outside|beyond|instead|\w{3,}less|refus\w+"
    r"|reject\w*|declin\w+|too (?:few|little)|only|unless|until|other than|den(?:y|ied|ies)|bar(?:s|red)?|ban(?:s"
    r"|ned)?|zero"
    r"|abandon\w*|cancel\w*|withdr\w+|hardly|rarely|seldom|few|little|remains?|longest|highest|largest"
    r"|most(?! recent| likely| of)|closed|un(?!der|i|til)\w{4,}|inaccessible"
    r"|suspend\w*|paus\w+|pending|await\w*|outstanding|still to|ineligible|invalid|incapable|incomplete|missing|lost"
    r"|spared?|free|same|constant|steady|intact"
    r"|originally|initially|previously|formerly|former|used to")
#: What stands between a denial and the thing that it denies: "no evidence of damage", "did not affect the calls".
LIGHT = ("evidence sign trace indication record mention instance case example hint sight report kind type form"
         " affect influence impact involve concern include contain part role reveal detect find show observe identify discover"
         " notice establish")
#: Where another clause begins.
CLAUSES = (r"but|while|whereas|although|though|because|if|when|whenever|(?<!\bat )once|unless|until|before|after"
           r"|which|who|whose|where"
           r"|rather than|instead of|as opposed to|despite|in spite of|notwithstanding|regardless of|due to|owing to"
           r"|so|(?:and|or)(?= (?:\w+ ){0,2}(?:no|not|never|none|without|nor)\b)")
#: Several ways to say that one thing has to come before another:
#: "only if signed", "not unless signed", "must be signed first".
#: The second phrase of a pair stands somewhere after the first one.
PRECONDITION = (
    (r"only", r"if|when|once|after|with|where"),
    (r"not|no|nobody|never|none|nothing|neither|no one", r"unless|until|without|before"),
    (r"without|unless|until", r"not|no|nobody|never|no one|forbidden|prohibited"),
    (r"must|have to|has to|needs? to|required|requires", r"before|first|prior to|in order to|beforehand"),
    (r"before", r"must|have to|has to|needs? to"),
    (r"essential|indispensable|vital|necessary|needed|required|prerequisite|precondition", r"to|for|before|if"),
)
#: The same in more ways. It is enough for "may leave if the manager agrees" and "needs the consent of the manager".
CONDITIONAL = (
    r"prerequisite|precondition|(?:necessary|essential) (?:condition|for|to)|(?:depend\w*|condition\w*"
    r"|contingent) (?:on|upon)"
    r"|subject to|only (?:on|upon)|(?:needs?|requir\w+) (?:\w+ ){0,2}(?:permission|authori[sz]ation|approval|consent)"
    r"|(?:can|may)\b.*\bafter\b.*\b(?:permission|authori[sz]ation|approval|consent)"
    r"|(?:can|may|allowed|permitted|entitled|permission)\b.*\b(?:if|provid(?:ed|ing)|(?:as|so) long as"
    r"|condition that|once)"
    r"|(?:if|provid(?:ed|ing)|(?:as|so) long as|once)\b.*\b(?:can|may|allowed|permitted|entitled|permission)")

#: Permission as a noun: "after obtaining the approval of the coordinator".
APPROVAL = "permission|approval|consent|authori[sz]ation|clearance|go-ahead"
#: How else a sentence can speak of a permission that somebody has to give.
APPROVED = (r"permi[ts]\w*|approv\w*|consent\w*|authori\w+|allow\w*|clear\w*|agree\w*|sign\w*|accept\w*|lets?|says?"
            r"|blessing")
#: What makes a condition the only one, besides "only".
EXCLUSIVE = (r"requir\w+|need(?:s|ed)?|necessary|essential|depend\w*|subject to|limited|restricted|reserved"
             r"|conditional|contingent"
             r"|not|no|never|without|before|first|exclusive\w*|solely|just|nothing|nobody|no one|prerequisite"
             r"|precondition")

#: Verbs and phrases that say whose statement it is. The second list needs a "that" to be one.
REPORTS = (
    r"according to|sa(?:y|ys|id)|claim(?:s|ed)?|argue[sd]?|believe[sd]?|thinks?|thought|allege[sd]?|insist(?:s|ed)?"
    r"|assert(?:s|ed)?|contend(?:s|ed)?|warn(?:s|ed)?|admit(?:s|ted)?|announce[sd]?|predict(?:s|ed)?"
    r"|conclude[sd]?|told|tells?|in (?:the )?(?:view|opinion|eyes|words) of|in (?:my|our|his|her|their) (?:view"
    r"|opinion)"
    r"|to my mind|as i see it|agree(?:s|d)? that|denied that|wrote|writes?")
REPORTS_WITH_THAT = (
    r"(?:find|finds|found|show|shows|showed|shown|note[sd]?|add(?:s|ed)?|explain(?:s|ed)?|report(?:s|ed)?|state[sd]?"
    r"|observe[sd]?|estimate[sd]?|suggest(?:s|ed)?|demonstrate[sd]?|confirm(?:s|ed)?|prove[sd]?|propose[sd]?"
    r"|recommend(?:s|ed)?|stress(?:es|ed)?|maintain(?:s|ed)?|hold(?:s)?|indicate[sd]?) that")

#: People and bodies that do, say or get something. Words on one line, up to a "|", mean the same to a reader.
PEOPLE = """
staff employee worker personnel workforce colleague team crew
team crew group unit department
customer client consumer buyer shopper purchaser
user account member subscriber
author researcher scientist scholar investigator academic writer expert specialist
firm company business organization organisation enterprise corporation employer
doctor physician clinician
analyst consultant adviser advisor
authority state government
council councillor municipality city town
minister ministry
critic opponent
journalist reporter newspaper press media
student pupil learner undergraduate
teacher instructor educator lecturer professor tutor
lawyer attorney solicitor counsel
manager management supervisor head leader boss executive director leadership
resident inhabitant citizen local
developer programmer engineer
attacker hacker intruder adversary criminal
person people individual
participant respondent subject attendee member
organizer organiser host coordinator
vendor supplier seller manufacturer provider maker retailer
kid child youngster minor
teenager adolescent youth
senior pensioner retiree elderly
technician mechanic
driver motorist
traveler traveller tourist visitor guest passenger
court judge tribunal
soldier troop army
owner landowner homeowner proprietor
household family
adult | infant baby | toddler | veteran | woman | man | girl | boy | parent | mother | father | grandparent | sibling
brother | sister | son | daughter | husband | wife | spouse | friend | neighbour neighbor | nurse | surgeon | patient
pharmacist | dentist | midwife | therapist | paramedic | caregiver carer | donor | principal | dean | librarian
graduate alumnus | apprentice trainee | intern | president | mayor | governor | senator | committee | board | parliament
congress | senate | cabinet | regulator | police | union | jury | prosecutor | defendant | plaintiff claimant | witness
clerk | secretary | treasurer | accountant | auditor | investor | shareholder | creditor | debtor | lender | borrower
bank | insurer | broker | contractor | subcontractor | freelancer | tenant | landlord | immigrant | refugee
chairman chairwoman chairperson chair | assistant aide | observer | pilot | pedestrian | cyclist | farmer |
 administrator admin | operator | editor | historian | economist | volunteer
candidate applicant | voter | inspector | founder | heir | trustee | prisoner inmate | officer | sailor | priest |
 bishop
king | queen | emperor | merchant trader | artist | actor | musician | athlete | coach | referee | player
"""

#: "Visitors" may become "people", but not "men".
ANYBODY = "person people individual"
NOT_ANYBODY = "man woman boy girl child kid adult infant baby toddler teenager youth senior veteran minor"

#: Adjectives that say which ones are meant: "open to new members" became "open to members".
RESTRICTIVE = """
new existing current former public private local foreign domestic eligible registered senior junior elected approved certified
licensed accredited paid unpaid online rural urban regional national international overseas full-time part-time first-time
permanent temporary weekend weekday seasonal annual daily unfinished completed damaged qualified skilled unskilled adult young
older elderly newer commercial noncommercial non-commercial residential industrial agricultural medical military municipal
federal nonprofit non-profit independent retired pregnant disabled employed unemployed self-employed married unmarried insured
uninsured vaccinated unvaccinated infected healthy sick low-income high-income surplus spare fresh frozen raw recycled reusable
disposable organic electric manual automatic small large severe serious minor major chronic acute outdoor indoor coastal inland
installed trained untrained authorized authorised verified unverified encrypted unencrypted active inactive final preliminary
"""

#: Nouns that an editor may take for each other. Another noun in an otherwise equal sentence means something else.
SYNONYMS = """
problem issue difficulty challenge trouble obstacle hurdle concern matter question
method approach way technique procedure process manner practice means
result outcome finding consequence effect impact influence
part section portion component element piece segment share
goal aim objective purpose target intention
task job duty assignment role work responsibility function
area field domain region zone sector district space landscape realm sphere
change modification alteration adjustment shift revision amendment
idea concept notion thought
reason cause explanation factor driver
example instance case illustration
benefit advantage plus gain merit value
drawback disadvantage downside weakness shortcoming limitation
amount quantity number volume level total sum
kind type sort form category class
house home residence dwelling property
car vehicle automobile
shop store outlet
film movie picture
road street route path
journey trip travel voyage tour
meal food dish
error mistake fault bug defect flaw slip
start beginning outset onset launch
end conclusion close finish completion ending
document paper text file record article
book volume title publication work
rule regulation guideline policy requirement
law statute act legislation
building structure facility premises
tool instrument device utility equipment gear
plan scheme strategy proposal programme program project initiative
study research investigation survey analysis examination review inquiry
test trial experiment check
meeting session gathering conference assembly
talk speech lecture presentation address
fee charge cost price expense rate
money funds funding capital finance budget
pay wage salary earnings income remuneration
illness disease sickness condition ailment
medicine drug medication
picture image photo photograph
message note mail notification notice
answer reply response
question query inquiry enquiry
danger risk hazard threat
chance opportunity possibility
skill ability talent competence capability
strength power force
speed pace rate velocity
size dimension extent scale scope
group team set collection cluster
list catalogue catalog register directory
course class lesson
garbage waste rubbish trash refuse
flat apartment
lift elevator
holiday vacation leave
autumn fall
soccer football
match game fixture
site location place spot position venue
garden yard
boat ship vessel
evidence proof
opinion view belief judgement judgment assessment
feeling emotion sentiment
limit boundary cap ceiling threshold
gap hole opening
increase rise growth
decrease drop decline reduction fall
delay wait postponement
damage harm
failure breakdown malfunction outage
fix repair remedy solution
update upgrade version edition release
data information detail fact figure statistic
order sequence
period time span phase stage duration term interval
aspect feature characteristic trait attribute quality property
connection link relation relationship tie association
decision choice ruling
discussion debate conversation dialogue
event incident occurrence episode
favour favor preference
help assistance support aid
history past background
job position post
need demand necessity
option alternative choice
overview summary outline
pattern trend tendency
situation circumstance state condition
step measure action move
topic subject theme issue
version variant
world globe earth planet
year twelvemonth
"""

#: "Reasonably reliable" is not "completely reliable".
DEGREES = ("completely fully entirely totally wholly exactly precisely absolutely perfectly utterly thoroughly highly extremely exceptionally"
           " severely intolerably unbearably profoundly immensely hugely vastly enormously heavily deeply gravely seriously",
           "partly partially broadly roughly approximately reasonably fairly somewhat relatively moderately rather slightly marginally barely"
           " mildly vaguely faintly loosely modestly")

#: Beginnings of words that turn the rest into something else: "hypertension" and "hypotension".
PREFIX_PAIRS = """
hyper hypo; inter intra; pre post; micro macro; endo exo; mono poly; uni multi; up down; in out; over under; homo hetero;
super sub; in ex; in de; im ex; im em; pro anti; milli micro; kilo mega; mega giga; giga tera; up out; on off; on out
"""

#: Two names for one place or time.
SAME_NAME = """
france french; britain british uk united kingdom; netherlands dutch; switzerland swiss; spain spanish; greece greek;
denmark danish; wales welsh; us usa united states america american; eu european union; un united nations; turkey turkish;
poland polish; sweden swedish; finland finnish; ireland irish; england english; germany german; norway norwegian;
monday friday weekday weekdays workday workdays; saturday sunday weekend weekends; jan january; feb february; mar march;
apr april; jun june; jul july; aug august; sep sept september; oct october; nov november; dec december
"""

#: Forms that no rule for endings finds.
IRREGULAR = """
be am is are was were been being; have has had having; do does did done; go goes went gone; find found; run ran; take took
taken; give gave given; make made; tell told; say said; write wrote written; keep kept; lead led; lose lost loss; send sent;
build built; hold held; begin began begun; break broke broken; choose chose chosen choice; drive drove driven; fall fell
fallen; grow grew grown; know knew known; leave left; meet met; pay paid payment; rise rose risen; sell sold sale; spend
spent; stand stood; teach taught; think thought; understand understood; win won; buy bought; bring brought; catch caught;
come came; get got gotten; hear heard; hide hid hidden; see saw seen; speak spoke spoken; steal stole stolen; throw threw
thrown; wear wore worn; show shown; draw drew drawn; feel felt; sleep slept; mean meant; forbid forbade forbidden;
withdraw withdrew withdrawn withdrawal; withhold withheld; shrink shrank shrunk; child children; man men; woman women; person people; mouse
mice; datum data; analyze analyse analysis analyses; crisis crises; hypothesis hypotheses; criterion criteria; medium media;
life lives; decide decision; conclude conclusion; reduce reduction; produce production; admit admission; permit permission;
extend extension; expand expansion; receive receipt reception; apply application; fail failure; succeed success; die death;
born birth; lay laid; shut; cut; put; set; let; hit; cost; die died dies dead death; agree agreement; renew renewal
"""

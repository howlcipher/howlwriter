"""Words that carry the meaning of a sentence: opposites, obligations, quantities, conditions, causes, people.

Only data. `statements.py` says what a change from one group to another means.
"""

from __future__ import annotations

#: Each line has the sides of one group. A word on one side may replace another of that side, not one of the other.
#: A side with "!" also denies the rest of its clause: "smoking is prohibited" says "do not smoke".
OPPOSITES = """
allow permit let grant approve accept authorize authorise admit approval acceptance permission
 | ! block forbid prohibit deny refuse reject ban bar disallow veto denial refusal rejection prohibition
increase rise grow climb expand gain raise surge growth higher | decrease fall drop decline reduce shrink cut lower
 fewer diminish lessen reduction
succeed success successful win pass triumph | ! fail failure unsuccessful lose mistake blunder
open reopen start begin launch commence | close stop halt cease shut end finish
add include insert attach contain inclusion addition cover | ! remove exclude delete omit strip exclusion removal deletion
keep retain preserve store save | ! delete discard erase lose destroy replace
remain persist stay continue | eliminate disappear vanish cease
enable activate | disable deactivate
safe secure secured protected harmless | unsafe insecure vulnerable exposed unprotected dangerous harmful risky
possible feasible able ability | ! impossible infeasible unable inability
true correct accurate valid right | ! false wrong incorrect inaccurate invalid
legal lawful | ! illegal unlawful
support endorse favor favour back welcome embrace applaud praise recommend commend accept approve
 | ! oppose criticize criticise condemn question resist lament criticism opposition reject
agree agreement | ! disagree disagreement
better | worse
best | worst
improve improvement enhance | worsen deteriorate
strengthen | weaken
good benefit advantage | harm disadvantage drawback damage
strength | weakness
positive favorable favourable | mixed | negative unfavorable unfavourable
effective | ineffective
useful helpful | useless unhelpful
refreshing impressive excellent great pleasant pleasing convincing reasonable admirable valuable worthwhile elegant
 brilliant delightful fair sound praiseworthy promising welcome fortunate sensible wise
 | disappointing poor bad terrible unpleasant unconvincing unreasonable excessive flawed dull tedious mediocre pointless
 unfair clumsy chore boring regrettable unfortunate alarming desperate foolish
high highest | low lowest
large larger largest big bigger biggest major | small smaller smallest minor
long longer longest | short shorter shortest
fast faster fastest quick rapid | slow slower slowest
strong stronger strongest | weak weaker weakest
wide wider broad broader | narrow narrower
early earlier earliest | late later latest
new newer newest | old older oldest
easy easier simple simpler | hard harder difficult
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
catch meet reach | ! miss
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
confirm prove verify | ! refute disprove contradict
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
    "must": r"must|(?:has|have|had) (?:got )?to|needs? to|needed to|(?<!the )requir(?:es?|ed|ing|ements?)|mandatory|compulsory"
            r"|obligatory|shall|obliged to|obligated to|mandate[sd]?|necessary",
    "should": r"should|ought to|discouraged?|prefer(?:able|ably)|better not|inadvisable"
              r"|recommend(?:s|ed|ing|ation|ations)?|advis(?:es?|ed|able)|encourage[sd]?|urge[sd]?",
    "forbidden": r"(?:must|shall|may|can|could) not|not (?:be )?(?:allowed|permitted|authori[sz]ed)(?: to)?"
                 r"|forbidden|prohibited|banned|disallowed|off limits",
    "optional": r"optional|voluntary|need not|(?:do|does|did) not (?:have to|need(?: to)?)|not (?:be )?(?:mandatory|required"
                r"|compulsory|obligatory|necessary)|no need (?:to|for)|unnecessary|free to|(?:requires?|required|needs?) no",
    "may": r"may",
    "can": r"can|able to|capable of|(?:allowed|permitted|authori[sz]ed|entitled|welcome) to|permission to",
    "will": r"will|going to",
    # How sure it is
    "likely": r"probabl[ey]|likely|in all likelihood|expect(?:s|ed)?|presumably|it is (?:\w+ )?expected that|expected to",
    "possible": r"might|could|possibly|perhaps|maybe|potentially|conceivably|possible that|it is possible(?! to)(?: that)?",
    "unsure": r"suggest(?:s|ed|ing)?|indicat(?:es?|ed|ing)|appear(?:s|ed)? to|it appear(?:s|ed)|seem(?:s|ed|ingly)?|apparently|reportedly"
              r"|allegedly|supposedly|tend(?:s|ed)? to|arguably|plausibl[ey]|unclear|uncertain|not (?:yet )?(?:certain|clear)"
              r"|(?:believed|thought|said|assumed|estimated) to|it is (?:\w+ )?(?:believed|thought|assumed|estimated|suspected)"
              r" that|(?:plan|hope|aim|intend|try|attempt)(?:s|ned|d|ed)? to|tries to|tried to"
              r"|(?:a )?(?:chance|risk|possibility) (?:of|that)",
    "unlikely": r"unlikely|improbable|doubtful|doubts? (?:that|if|whether)|little (?:chance|likelihood|prospect)"
                r"|hardly (?:likely|going to)",
    "sure": r"certainly|definitely|undoubtedly|without (?:a |any )?doubt|no doubt|prove[sdn]?|proof|guarantee[sd]?"
            r"|conclusively|inevitably|invariably|always|(?:is|are) (?:certain|sure)(?: that| to)?",
    # How many, how often
    "all": r"all|every|each|every(?:one|body|thing|where)",
    "any": r"any|any(?:one|body)|whoever|whichever|whatever",
    "most": r"most|(?:the )?majority|mostly|usually|largely|typically|generally|normally|mainly|predominantly"
            r"|in general|as a rule|for the most part|primarily|chiefly|principally|(?:almost|nearly) (?:all|every\w*)",
    "many": r"many|numerous|often|frequently|a lot of|lots of|much of|commonly|regularly",
    "some": r"some|several|a few|sometimes|occasionally|partly|partially|in part|a number of|at times"
            r"|a handful of|one or more|selected|somewhat|there (?:are|were)(?= (?:\w+ ){1,3}(?:who|that|which))"
            r"|not (?:all|every\w*|always)|certain(?= \w+s\b)",
    "few": r"few|rarely|seldom|hardly(?: ever| any| anyone| anybody)?|barely|scarcely|a minority of|little"
           r"|almost (?:no|none|never|nobody|nothing)|not (?:many|much|often)",
    "both": r"both",
    "either": r"either|one of",
    "only": r"only(?! (?:#|(?:a|an|one)\b))|solely|exclusively|nothing but|no(?: ?one| ?body) but|(?:limited|restricted|confined)"
            r" to|reserved for|alone",
    "except": r"except(?: for| that| in)?|apart from|other than|excluding|with the exception of|aside from|save for"
              r"|(?:all|every\w*(?: \w+)?) but",
    "at least": r"at least|no (?:fewer|less|shorter|younger) than|not less than|a minimum of|or more|or higher|or above|or later",
    "at most": r"at most|(?:no|not) (?:more|longer|higher|older|larger|bigger) than|a maximum of|up to|or (?:fewer|less|lower"
               r"|below|earlier)|at the most",
    "more than": r"(?:more|greater|longer|older|higher) than(?= #)|exceed(?:s|ed|ing)?|in excess of|(?:over|above)(?= #)",
    "less than": r"(?:less|fewer|younger|shorter|lower) than(?= #)|(?:under|below)(?: the age of)?(?= #)",
    "about": r"approximately|roughly|circa|an estimated|(?:about|around|some)(?= #)|or so",
    "almost": r"almost|nearly|virtually|close to|practically|just under",
    "also": r"as well as|not only|but also|in addition to|along with",
    "too": r"too(?= \w)|overly|excessively",
    # Under which condition
    "only if": r"only (?:if|when|once|where|after|with)|if and only if",
    "even if": r"even (?:if|when)",
    "unless": r"unless|except (?:if|when)",
    "if": r"if|when|whenever|(?<!at )once|(?:as|so) long as|provid(?:ed|ing)(?: that)?|in case(?: of)?|in the event (?:that|of)"
          r"|assuming(?: that)?|on condition that|given that",
    "until": r"until|till",
    "though": r"although|(?:even )?though|despite|in spite of|notwithstanding|regardless of|nevertheless|nonetheless|but",
    # What came first
    "before": r"before|prior to|ahead of|earlier than|preced(?:es?|ed|ing)|by the time",
    "after": r"after|following|subsequent to|later than|having(?= \w+(?:ed|en|wn|id|ne|de|lt|ng)\b)",
    "then": r"(?:and )?then|(?:and )?afterwards?|(?:and )?subsequently|after which|whereupon",
    "ahead": r"beforehand|in advance",
    "since": r"since",
    "within": r"within",
    "by": r"by(?= (?:#|the end of|noon|midnight|tomorrow|next|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
          r"|january|february|march|april|mai|june|july|august|september|october|november|december))|no later than"
          r"|at the latest",
    "from": r"(?:starting|beginning) (?:from|on|in)|effective (?:from|(?:on|in)(?= #))|as of"
            r"|from(?= (?:#|\w+ (?:#|on(?:wards?)?)))",
    # What caused what
    "because": r"because(?: of)?|due to|owing to|thanks to|as a (?:result|consequence) of|on account of"
               r"|for the reason that|on the grounds that",
    "causes": r"caus(?:es?|ed|ing)(?! by)|(?:leads?|led|leading) to|result(?:s|ed|ing)? in|trigger(?:s|ed|ing)?(?! by)"
              r"|g[ia]ves? rise to|br(?:ings?|ought) about(?! by)|responsible for",
    "caused by": r"(?:caused|triggered|brought about) by|result(?:s|ed|ing)? from|(?:stem(?:s|med)?|arises?|arose) from",
    "adds to": r"contribut(?:es?|ed|ing) to|(?:a|one) factor in|play(?:s|ed)? a (?:role|part) in",
    "linked": r"associated with|correlat(?:es?|ed|ion|ions)(?: with| between)?|linked (?:to|with)|related to"
              r"|connected (?:to|with)|(?:connection|link|relationship|association) between|coincid(?:es?|ed) with",
    "so": r"therefore|thus|hence|consequently|as a result|so that|(?<=, )so(?! far)|(?<=and )so",
}

#: What denies its whole clause. Two of the first kind are still one denial ("neither ... nor"), one of each are none.
DENIALS = (
    r"not|never|no longer|nobody|no one|nothing|none|neither|nor|no|(?:has|have|had) yet to",
    r"fail(?:s|ed|ing)? to|unable to|cease[sd]? to|(?:refuse|decline)[sd]? to|forg[eo]t(?:s|ten)? to|neglect(?:s|ed)? to"
    r"|stop(?:s|ped)?(?= \w+ing)|unlikely|improbable|doubtful|doubts? (?:that|if|whether)"
    r"|little (?:chance|likelihood|prospect)|hardly (?:likely|going to)",
)
#: What denies only the words after it.
DENIALS_AFTER = r"without|lack(?:s|ed|ing)?(?: of)?|absence of|rather than|instead of|as opposed to|free (?:of|from)|unless"
#: Where another clause begins.
CLAUSES = (r"but|while|whereas|although|though|because|if|when|whenever|(?<!at )once|unless|until|before|after|which|who|whose|where"
           r"|rather than|instead of|as opposed to|so|(?:and|or)(?= (?:\w+ ){0,2}(?:no|not|never|none|without|nor)\b)")
#: Several ways to say that one thing has to come before another:
#: "only if signed", "not unless signed", "must be signed first".
#: The second phrase of a pair stands somewhere after the first one.
PRECONDITION = (
    (r"only", r"if|when|once|after|with|where"),
    (r"not|no|nobody|never|none|nothing|neither|no one", r"unless|until|without|before"),
    (r"without|unless|until", r"not|no|nobody|never|no one|forbidden|prohibited"),
    (r"must|have to|has to|needs? to|required|requires", r"before|first|prior to|in order to|beforehand"),
    (r"before", r"must|have to|has to|needs? to"),
)

#: Verbs and phrases that say whose statement it is. The second list needs a "that" to be one.
REPORTS = (
    r"according to|sa(?:y|ys|id)|claim(?:s|ed)?|argue[sd]?|believe[sd]?|thinks?|thought|allege[sd]?|insist(?:s|ed)?"
    r"|assert(?:s|ed)?|contend(?:s|ed)?|warn(?:s|ed)?|admit(?:s|ted)?|announce[sd]?|predict(?:s|ed)?"
    r"|conclude[sd]?|told|tells?|in (?:the )?(?:view|opinion|eyes|words) of|in (?:my|our|his|her|their) (?:view|opinion)"
    r"|to my mind|as i see it|agree(?:s|d)? that|denied that|wrote|writes?")
REPORTS_WITH_THAT = (
    r"(?:find|finds|found|show|shows|showed|shown|note[sd]?|add(?:s|ed)?|explain(?:s|ed)?|report(?:s|ed)?|state[sd]?"
    r"|observe[sd]?|estimate[sd]?|suggest(?:s|ed)?|demonstrate[sd]?|confirm(?:s|ed)?|prove[sd]?|propose[sd]?"
    r"|recommend(?:s|ed)?|stress(?:es|ed)?|maintain(?:s|ed)?|hold(?:s)?|indicate[sd]?) that")

#: People and bodies that do, say or get something. Words on one line, up to a "|", mean the same to a reader.
PEOPLE = """
staff employee worker personnel workforce colleague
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
person people individual participant respondent subject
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
pilot | pedestrian | cyclist | farmer | administrator admin | operator | editor | historian | economist | volunteer
candidate applicant | voter | inspector | founder | heir | trustee | prisoner inmate | officer | sailor | priest | bishop
king | queen | emperor | merchant trader | artist | actor | musician | athlete | coach | referee | player
"""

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
withdraw withdrew withdrawn withdrawal; shrink shrank shrunk; child children; man men; woman women; person people; mouse
mice; datum data; analyze analyse analysis analyses; crisis crises; hypothesis hypotheses; criterion criteria; medium media;
life lives; decide decision; conclude conclusion; reduce reduction; produce production; admit admission; permit permission;
extend extension; expand expansion; receive receipt reception; apply application; fail failure; succeed success; die death;
born birth; lay laid; shut; cut; put; set; let; hit; cost; die died dies dead death; agree agreement; renew renewal
"""

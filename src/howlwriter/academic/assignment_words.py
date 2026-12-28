"""Words that assignments and rubrics use about any paper: its parts, form, sources, quality and grading.

"Strong introduction and conclusion", "Papers must be submitted by Friday" and "Main points are sufficiently
supported with evidence" consist of nothing else, so there is nothing to look for in the text of a paper. One
other word, such as "tides", makes a sentence a matter of content.

LIMIT_WORDS and CITING_WORDS are exact, because stated_rules.py reads numbers from sentences of these words.
FORM_WORDS is wider and only says what cannot be looked for. A word belongs there if it fits a paper on any
topic. "Risk" and "recommendation" do not: a paper that keeps such a requirement uses these words.

PAPER_WORDS are those of FORM_WORDS that name the paper, a part of it, its language or its grading. Without
one, a sentence is not about the paper, whatever its other words are: "Internet of Things", "Access points".
"""

from __future__ import annotations

import re

LIMIT_WORDS = frozenset("""
    a all an and any are as at be being but by can cannot do does for from go have has in into is it its may
    more must need needs no not of on only or over shall should than that the there these this to total under
    up use used using will with within without you your been
    about above approximately around below between exactly exceed fewer ideally least less limit limited
    longer max maximum min minimum most number preferably roughly shorter which
    assignment body content document essay final full main memo paper proposal reflection report response
    submission text typed work
    contain contains include included includes including keep provide required requirement requirements stay
    submit write written brief concise short double spaced spacing long length count counted counting
    exclude excluded excludes excluding instead page pages word words
    arial calibri current font fonts margin margins new person recent roman side sides size times
    article articles citation citations cite cited cites citing journal papers publication publications
    reference references source sources studies study works
    academic additional authoritative credible different distinct external high journals outside peer
    quality refereed reliable reputable reviewed scholarly separate support supported supporting supports
    apa back bibliography format formatted front style
""".split())

#: With these a sentence says how to cite, and still nothing about the topic. A title page is another matter.
CITING_WORDS = (LIMIT_WORDS - {"front"}) | frozenset("""
    accurate accurately according add appropriate appropriately argument arguments attach claim claims
    complete consistent consistently correct correctly each end every evidence fact facts factual follow
    following formatting full guidelines ideas information list once parenthetical proper properly rules
    statement statements throughout
""".split())

#: What a paper has, also in the plural.
_PAPER_NOUNS = """
    abbreviation abstract acknowledgment acronym annotation argument article assignment assumption
    bibliography bullet caption citation claim comma conclusion contraction convention counter
    counterargument counterclaim deadline document draft essay figure finding font footer footnote grade
    grader graph graphic guideline head header heading hook idea illustration image instruction instructor
    introduction limit manuscript margin outline page paper paragraph paraphrase professor progression
    project proposal quotation quote reader reference reflection report requirement response revision rubric
    section sentence sequence source subheading submission subsection subtitle summary table tense term
    thesis title tone topic transition tutor typo word
"""
_PAPER_OTHERS = """
    appendices appendix arial back bibliographic calibri cambria clarity coherence cohesion diction doc
    documentation documented docx due edit edited editing evidence exposition format formatted formatting
    front garamond graded grading grammar grammatical helvetica indentation indented jargon language late
    length mechanics organization originality pdf person plagiarism points proofread proofreading punctuation
    reasoning research researched revise revised revising roman sequencing slang sophistication spaced
    spacing spelling structure structured style submit submits submitted submitting support supported
    supporting supports syllabus syntax syntheses synthesis text theses turnitin usage verdana vocabulary
    voice work writing written
"""
#: Also in the plural.
_NOUNS = """
    advice approach area aspect attachment attention audience author background blog board book boundary
    break card category chapter chart choice class classmate clause cliche college colloquialism column
    combination commitment concept connection connector context contradiction contribution conversation
    course date day definition degree depth description development diagram dictionary direction discussion
    edition editor effort element endnote entry error evaluation exam example exception expectation
    explanation expression field file fragment friend front generalization genre goal handbook handout hour
    implication impression inch infraction insight interpretation issue item judgment key kind lecture lesson
    letter level line literature manual material meaning member message mind minute mistake module month name
    norm noun objective observation opinion order pair parameter parenthesis part peer percent percentage
    period periodical person perspective phrase picture piece portal position presentation problem product
    prompt pronoun proof purpose qualification quality quantity question range relation relationship
    researcher resource reviewer rule sample scale scholar segment selection semester sense sign site skill
    slide splice stage stance standard step strength student subject suggestion symbol synonym target teacher
    template textbook theme thing thought thread time university url use verb version viewpoint violation
    visit visual way week weight worker writer year
"""
#: Also with "s", "ed" and "ing".
_VERBS = """
    accept access accompany achieve acknowledge add address adhere advance affect align allow analyse analyze
    annotate answer anticipate appear apply approve argue arrange articulate ask assemble assess assign
    assume attach attempt attend attribute avoid award back balance base call capitalize catch change check
    choose claim clarify close collaborate collect comment communicate compile complete comply compose
    conclude conduct conform connect consider consist consult contain continue contribute control convey
    convince copy correct count cover craft create credit critique deduct defend define demonstrate describe
    detail determine develop discover discuss display disregard distract divide document draft earn edit
    elaborate eliminate email emphasize employ encourage end engage enhance ensure establish evaluate evolve
    exceed excel exhibit expand expect explain explore express facilitate fail fall fill find finish fit fix
    flow focus fold follow form format formulate frame fulfill gather give grab grant group guide hand handle
    help highlight hold identify ignore illustrate impress improve incorporate increase indent indicate
    inform insert instruct integrate intend interest interpret introduce italicize join judge justify keep
    label lack lay lead learn limit link list locate look lose maintain make mark match matter mention
    minimize miss move narrow need note number object occur offer omit open organize outline paraphrase
    participate penalize perform persuade place plagiarize plan please point post prefer prepare present
    print proceed produce progress promote proofread prove provide publish pull punctuate quote read reason
    receive recognize refer reflect refute reinforce reject relate rely remain remember remove repeat replace
    report represent request require research respect respond rest restate result retain return reveal review
    revise save score seek seem select separate sequence serve share shorten show skip space specify spell
    staple start state stay strengthen stress structure study succeed suggest summarize supplement synthesize
    tell thank think tie title touch transition treat try turn type underline understand unify upload utilize
    value vary view wait want weigh wish work
"""
#: Also with "ly".
_ADJECTIVES = """
    absolute academic accidental active actual adept adequate advanced alternate analytical apparent
    argumentative attentive available average aware basic bibliographic bold brief broad careful casual
    central certain clean clear close coherent cohesive colloquial colorful common compelling competent
    complete complex comprehensive concise concrete confident consecutive controversial conventional
    conversational cooperative courteous creative credible critical current deep defensible descriptive
    different difficult diligent direct disciplinary distinct due dull effective electronic elegant eloquent
    emotional entire equal evident exact excellent exceptional excessive explicit extensive external extra
    extreme factual fair familiar favorable final fine first fluent formal frequent fresh full general
    generous genuine good graceful grammatical great hard high holistic ideal illogical immediate important
    impressive inaccurate inadequate inappropriate incoherent incomplete inconsistent incorrect independent
    individual ineffective informal initial insightful insufficient intellectual intelligible internal
    irrelevant judicious keen key large last late lengthy linear literal logical long loose low main major
    manageable meaningful mechanical middle minimal minor narrow natural neat necessary negative neutral new
    nice normal noticeable numerous objective obvious occasional online open opposing optional original other
    outstanding overall parenthetical partial particular passive past perfect periodic personal persuasive
    plain polished poor positive possible potential powerful precise preliminary present previous primary
    professional proficient profound purposeful quick rambling rare recent redundant regular relevant
    reliable reputable respectful rhetorical rich rigorous rough scholarly secondary serious severe short
    significant similar single skillful slight small smooth solid sophisticated sound special specific
    standard strategic strict strong subjective substantial substantive subtle successful sufficient suitable
    superficial superior sure technical thorough thoughtful tight timely top total transitional true typical
    unclear unique usual vague valid vivid weak whole wide wrong
"""
_OTHERS = """
    ability acceptable accessible achievable across after again against agreement alignment allotted almost
    alone along alphabetical already also although always am american among analysis another anyone anything
    apart applicable appropriateness april arguable arguably argumentation aside assistance august b because
    been before began begin beginning begins begun behind believable best better beyond biased blackboard
    block both bottom british broader brought bulleted buttress c came canvas checker chose chosen clip clips
    com come comes coming comparable completeness completion complexity compliance considerable contents
    contestable controlling corner could creativity criteria criterion crystal curriculum cut d debatable
    december default departmental did doing done down drawn drew dropbox during e earlier early easier easily
    easy edu eight either eleven else emphasis english enough especially etc etiquette even ever everyone
    everything except exciting existing f family february feedback few fifth fitting five flexible followup
    forget forgotten forum four fourth free friday further furthermore gave get gets getting given goes going
    google groundwork guidance had half handwritten hanging having he heavily held her here hers highest him
    his how however hundred i identifiable if importance info inside integration integrity internet intext
    italic italics itself january joint july june just kept knowledge knowledgeable known l larger largest
    layout led left lesser let library like likely little logic lost m made makeup manner many march me
    meanwhile meet meeting meets memorable met microsoft midnight might mine mini minus misspelled
    misspelling misspellings mix monday moodle moreover mostly ms much multi multiple my n nd near neither
    never newer news next nine nobody none nonexistent noon nor nothing november now o october off often old
    older omitted one ones onscreen onto organisation organise organised others otherwise ought our ours out
    overly owl own paid parentheses per perfection perhaps permitted persuasion pg photocopied photocopy
    phrasing planned plausible plus pm policy pp prior proven pt publicly put puts putting questionable
    quizzes ran rather rd readable reasonable reasonably recognizable referencing referred referring
    regarding reiteration relevance relevancy remarkable responsible right rtf run running s said same
    saturday saying says scene scholarship second see self sent september serif set sets setting seven
    several she sheet shown signed significance simple simplicity simply since six so some someone something
    sometimes somewhat soon sparingly specificity spoken st stand standing stands status still stood stopped
    story sub subheader such sunday supplemental supplementary synopsis t take taken takes taking taught
    technique ten th their theirs them themselves then therefore they third those though thousand three
    through thursday thus together told tolerance tolerated tomorrow tonight too topical toward towards
    tuesday twelve twice two ultimately unacceptable unbiased understandable understood unemotional unity
    unless unnecessary until untitled updated upon us useful validity valuable variety various very via
    visible was we web website websites wednesday weekday weekend well went were what whatever when whenever
    where wherever whether while who whom whose why wider wikipedia worth worthwhile would wrap wrote www yes
    yet yours yourself zero
"""


def _also(word: str, ending: str) -> str:
    """The word with "s", "ed", "ing" or "ly": "studies", "revised", "planning", "clearly"."""
    if ending != "ing":
        word = re.sub(r"(?<![aeiou])y$", "i", word)
    if ending == "s":
        return word + ("es" if re.search(r"(?:[isxz]|[cs]h)$", word) else "s")
    if ending == "ly":
        return re.sub(r"le$|(?<=l)l$", "", word) + ("ally" if word.endswith("ic") else "ly")
    if re.search(r"^[^aeiou]+[aeiou][bdgmnpt]$", word):
        return word + word[-1] + ending
    return re.sub(r"(?<!e)e$" if ending == "ing" else r"e$", "", word) + ending


def _forms(words: str, *endings: str) -> frozenset[str]:
    return frozenset(form for word in words.split() for form in (word, *(_also(word, e) for e in endings)))


PAPER_WORDS = _forms(_PAPER_NOUNS, "s") | _forms(_PAPER_OTHERS)
#: An instruction begins with one of these.
VERBS = _forms(_VERBS) | set("cite double include keep provide put submit support type use write".split())
FORM_WORDS = (LIMIT_WORDS | CITING_WORDS | PAPER_WORDS | _forms(_NOUNS, "s")
              | _forms(_VERBS, "s", "ed", "ing") | _forms(_ADJECTIVES, "ly") | _forms(_OTHERS))


def words_of(text: str) -> set[str]:
    """The words of a text in small letters."""
    return set(re.findall(r"[^\W\d_]+", text))

# Knowledge graph schema

## Node types
| Type | Key properties |
|---|---|
| Course | code, title, ECTS, level (BSc/MSc), semester, year, url |
| Concept | label, group, aliases |
| Track | Advanced or Applied Economics and Finance |
| Department | name, abbreviation (e.g. ECON) |
| Discipline | CBS academic discipline |
| Programme | code, name, level |
| Literature (planned) | title, authors, year |

## Relationship types
| Relationship | From → To | Source in course page |
|---|---|---|
| TEACHES | Course → Concept | Learning objectives, course content |
| APPLIES | Course → Concept | Objectives that use the concept as a tool ("Apply…", "Estimate…") |
| REQUIRES | Course → Concept | Prerequisites, "builds on…" sentences |
| PREREQUISITE | Course → Course | Prerequisites |
| PART_OF | Course → Programme | Programme listing |
| ASSIGNS (planned) | Course → Literature | Literature list |
| BROADER | Concept → Concept | concepts.yaml (hypothesis testing → inferential statistics) |
| BUILDS_ON | Concept → Concept | concepts.yaml (linear regression → inferential statistics) |
| IN_TRACK | Course → Track | Core courses only, by course-code group (e.g. KAN-CEAD… / KAN-CEAP…); electives are open to all tracks |
| COORDINATED_BY | Course → Department | Course coordinators |
| IN_DISCIPLINE | Course → Discipline | Main academic disciplines |

## Example triples
- (Quantitative Methods, TEACHES, Hypothesis testing)
- (Applied Econometrics, APPLIES, Hypothesis testing)
- (Econometric Analysis of Firm Data, REQUIRES, Linear regression)
- (Linear regression, BUILDS_ON, Inferential statistics)
- (Econometrics, PART_OF, BSc EBA)

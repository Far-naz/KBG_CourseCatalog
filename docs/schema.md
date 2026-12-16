# Knowledge graph schema

## Node types
| Type | Key properties |
|---|---|
| Course | code, title, ECTS, level (BSc/MSc), semester, year, url |
| Concept | name, aliases |
| Programme | code, name, level |
| Literature | title, authors, year |

## Relationship types
| Relationship | From → To | Source in course page |
|---|---|---|
| TEACHES | Course → Concept | Learning objectives |
| USES | Course → Concept | Course content, prerequisites |
| PREREQUISITE | Course → Course | Prerequisites |
| PART_OF | Course → Programme | Programme listing |
| ASSIGNS | Course → Literature | Literature list |
| RELATED_TO | Concept → Concept | Co-occurrence / embedding similarity |

## Example triples
- (Statistics I, TEACHES, Inferential statistics)
- (Econometrics, USES, Inferential statistics)
- (Econometrics, PART_OF, BSc EBA)

"""datagen — synthetic dataset pipeline for Prototype V2.

Implements SYNTHETIC_DATA_SPEC.docx v1.0:

recipe.py     the normative array-generation recipe (+ edge-case hooks)
tiers.py      the full instance catalogue (T1-T4, edge, invalid) as data
writer.py     deterministic renderers + LF-safe file writing (byte-identical)
generator.py  InstanceSpec -> instance folder on disk
loader.py     load_instance(path) -> ProblemInstance, strict validation
validator.py  Section-8 QA checks -> per-instance validation reports
"""

"""Registry describing every repeatable CV section.

One generic pair of views (add/edit, delete) drives all sections. The registry
keeps the URL slug, model, form, copy and item template in a single place so a
new section only needs a model, form and a small display partial.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import forms, models


@dataclass(frozen=True)
class SectionSpec:
    slug: str
    model: type
    form: type
    title: str
    description: str
    icon: str
    add_label: str
    empty: str
    item_template: str


SECTIONS: dict[str, SectionSpec] = {
    spec.slug: spec
    for spec in (
        SectionSpec(
            slug="experience",
            model=models.WorkExperience,
            form=forms.WorkExperienceForm,
            title="Work experience",
            description="Roles, employers, dates and what you achieved in each.",
            icon="💼",
            add_label="Add experience",
            empty="No work experience yet. Add your most recent role first.",
            item_template="cvs/partials/items/experience.html",
        ),
        SectionSpec(
            slug="education",
            model=models.Education,
            form=forms.EducationForm,
            title="Education & training",
            description="Degrees, schools, dates and grades.",
            icon="🎓",
            add_label="Add education",
            empty="No education added yet — include your highest qualification.",
            item_template="cvs/partials/items/education.html",
        ),
        SectionSpec(
            slug="skills",
            model=models.Skill,
            form=forms.SkillForm,
            title="Skills",
            description="Technical, digital and soft skills recruiters should see.",
            icon="🛠️",
            add_label="Add skill",
            empty="No skills yet. Add the tools and strengths you want to be known for.",
            item_template="cvs/partials/items/skills.html",
        ),
        SectionSpec(
            slug="languages",
            model=models.CVLanguage,
            form=forms.CVLanguageForm,
            title="Languages",
            description="Languages you speak and your CEFR proficiency level.",
            icon="🌍",
            add_label="Add language",
            empty="No languages yet. Add at least the languages you work in.",
            item_template="cvs/partials/items/languages.html",
        ),
        SectionSpec(
            slug="projects",
            model=models.Project,
            form=forms.ProjectForm,
            title="Projects",
            description="Personal, academic or open-source work that proves your skills.",
            icon="🚀",
            add_label="Add project",
            empty="No projects yet. A side project can be stronger than another job bullet.",
            item_template="cvs/partials/items/projects.html",
        ),
        SectionSpec(
            slug="certifications",
            model=models.Certification,
            form=forms.CertificationForm,
            title="Certifications",
            description="Certificates, licences and the bodies that issued them.",
            icon="📜",
            add_label="Add certification",
            empty="No certifications yet. Add anything that is still valid and relevant.",
            item_template="cvs/partials/items/certifications.html",
        ),
        SectionSpec(
            slug="references",
            model=models.Reference,
            form=forms.ReferenceForm,
            title="References",
            description="People who can vouch for your work. Share only with consent.",
            icon="🤝",
            add_label="Add reference",
            empty="No references yet. Many CVs simply say “Available on request”.",
            item_template="cvs/partials/items/references.html",
        ),
        SectionSpec(
            slug="additional",
            model=models.AdditionalEntry,
            form=forms.AdditionalEntryForm,
            title="Additional information",
            description="Publications, courses, volunteering, memberships, honours and interests.",
            icon="🏅",
            add_label="Add entry",
            empty="No additional entries yet — keep this section relevant to the role.",
            item_template="cvs/partials/items/additional.html",
        ),
    )
}


def get_section(slug: str) -> SectionSpec | None:
    return SECTIONS.get(slug)


def section_items(cv, spec: SectionSpec) -> list:
    """Entries of one section for ``cv`` using the reverse accessor."""
    accessor = spec.model._meta.get_field("cv").remote_field.get_accessor_name()
    return list(getattr(cv, accessor).all())


def editor_sections(cv) -> list[dict]:
    """Section context for the editor page."""
    return [{"spec": spec, "items": section_items(cv, spec)} for spec in SECTIONS.values()]

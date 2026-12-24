"""Generic form engine: read every field on a page, fill what the profile answers, flag the rest.

Works on any label-based form. The ATS-specific fillers only tell it which URL to open
and add a few tweaks. It NEVER clicks a submit/apply button.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .answers import COVER, RESUME, SUBMIT, answer_for, intentionally_blank, pick_option

log = logging.getLogger(__name__)

# Collects fields in one frame. Each field element gets data-ja="<n>" so Python can find it again.
_COLLECT_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const clean = t => (t || '').replace(/\s+/g, ' ').replace(/\*/g, '').trim();
  const labelOf = el => {
    if (el.getAttribute('aria-labelledby')) {
      const t = el.getAttribute('aria-labelledby').split(/\s+/)
        .map(id => document.getElementById(id)).filter(Boolean).map(n => n.innerText).join(' ');
      if (clean(t)) return clean(t);
    }
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l && clean(l.innerText)) return clean(l.innerText); }
    const wrap = el.closest('label'); if (wrap && clean(wrap.innerText)) return clean(wrap.innerText);
    if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
    // Walk up a few levels looking for a label/legend-like element.
    let p = el.parentElement;
    for (let i = 0; i < 5 && p; i++, p = p.parentElement) {
      const l = p.querySelector('label, legend, [class*="label"], [class*="question"]');
      if (l && !l.contains(el) && clean(l.innerText)) return clean(l.innerText);
    }
    return clean(el.placeholder || el.name || '');
  };
  const groupLabel = el => {
    const fs = el.closest('fieldset'); if (fs) { const lg = fs.querySelector('legend'); if (lg) return clean(lg.innerText); }
    const grp = el.closest('[role="radiogroup"], [role="group"]');
    if (grp) { if (grp.getAttribute('aria-labelledby')) { const n = document.getElementById(grp.getAttribute('aria-labelledby')); if (n) return clean(n.innerText); }
               if (grp.getAttribute('aria-label')) return clean(grp.getAttribute('aria-label')); }
    let p = el.parentElement;
    for (let i = 0; i < 6 && p; i++, p = p.parentElement) {
      const l = p.querySelector(':scope > label, :scope > legend, :scope > [class*="label"], :scope > [class*="question"]');
      if (l && !l.contains(el) && clean(l.innerText)) return clean(l.innerText);
    }
    return '';
  };
  // Fresh numbering on every pass, so stale tags from an earlier pass can't collide.
  for (const old of document.querySelectorAll('[data-ja]')) old.removeAttribute('data-ja');
  const out = []; let n = 0;
  const tag = el => { el.setAttribute('data-ja', String(n)); return String(n++); };
  const groups = {};
  for (const el of document.querySelectorAll('input, textarea, select')) {
    const type = (el.type || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset', 'search'].includes(type)) continue;
    if (type === 'file') { out.push({id: tag(el), kind: 'file', label: labelOf(el) + ' ' + (el.name || '') + ' ' + (el.id || '')}); continue; }
    if (!vis(el) && type !== 'radio' && type !== 'checkbox') continue;
    if (el.disabled || el.readOnly) continue;
    // Hidden mirrors that custom dropdowns keep for form validation.
    if (type !== 'radio' && type !== 'checkbox' && el.getAttribute('aria-hidden') === 'true') continue;
    if (type === 'radio' || type === 'checkbox') {
      const key = type + ':' + (el.name || groupLabel(el));
      const optLabel = labelOf(el);
      if (!groups[key]) { groups[key] = {kind: type, label: groupLabel(el) || optLabel, options: [], ids: [], checked: false}; out.push(groups[key]); }
      groups[key].options.push(optLabel); groups[key].ids.push(tag(el)); if (el.checked) groups[key].checked = true;
      continue;
    }
    const role = el.getAttribute('role');
    const combo = role === 'combobox' || el.getAttribute('aria-autocomplete') === 'list' || !!el.closest('[class*="select__control"]');
    out.push({
      id: tag(el), kind: el.tagName === 'SELECT' ? 'select' : (combo ? 'combobox' : (el.tagName === 'TEXTAREA' ? 'textarea' : 'text')),
      type, label: labelOf(el), name: el.name || '', required: el.required || el.getAttribute('aria-required') === 'true',
      value: el.tagName === 'SELECT' ? (el.selectedIndex > 0 ? el.value : '') : el.value,
      options: el.tagName === 'SELECT' ? [...el.options].map(o => clean(o.text)) : [],
    });
  }
  // Yes/No button groups (Ashby and others render these instead of radios).
  for (const c of document.querySelectorAll('div, fieldset')) {
    const btns = [...c.querySelectorAll(':scope > button, :scope > div > button')].filter(b => vis(b));
    if (btns.length !== 2) continue;
    const texts = btns.map(b => clean(b.innerText).toLowerCase());
    if (!(texts.includes('yes') && texts.includes('no'))) continue;
    if (btns.some(b => b.hasAttribute('data-ja'))) continue;
    out.push({kind: 'buttons', label: groupLabel(btns[0]), options: btns.map(b => clean(b.innerText)), ids: btns.map(tag)});
  }
  return out;
}
"""

_HIGHLIGHT_JS = """(ids) => { for (const id of ids) { const el = document.querySelector(`[data-ja="${id}"]`);
  if (el) { el.style.outline = '3px solid #e5484d'; el.style.outlineOffset = '2px'; } } }"""

_BANNER_JS = """(msg) => { const d = document.createElement('div'); d.id = 'jobagent-banner';
  d.textContent = msg; d.style.cssText = 'position:fixed;z-index:2147483647;top:0;left:0;right:0;padding:10px 16px;' +
  'background:#1f5f4a;color:#fff;font:600 14px -apple-system,system-ui,sans-serif;text-align:center;box-shadow:0 2px 8px rgba(0,0,0,.2)';
  d.onclick = () => d.remove(); document.getElementById('jobagent-banner')?.remove(); document.body.appendChild(d); }"""


@dataclass
class FillReport:
    filled: list[str] = field(default_factory=list)
    unfilled: list[dict] = field(default_factory=list)   # fields we couldn't answer (dicts from _COLLECT_JS)
    uploaded: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _loc(frame, fid: str):
    return frame.locator(f'[data-ja="{fid}"]').first


def safe_click(locator) -> bool:
    """Click, unless the element looks like a submit button."""
    try:
        text = (locator.inner_text(timeout=1000) or "") + " " + (locator.get_attribute("value") or "")
        if SUBMIT.search(text.strip()) or (locator.get_attribute("type") or "").lower() == "submit":
            log.warning("refusing to click %r", text.strip())
            return False
        locator.click(timeout=3000)
        return True
    except Exception as e:
        log.info("click failed: %s", e)
        return False


def collect(frame) -> list[dict]:
    try:
        return frame.evaluate(_COLLECT_JS)
    except Exception as e:
        log.info("collect failed in frame %s: %s", frame.url, e)
        return []


def fill_field(frame, f: dict, value: str) -> bool:
    """Put one answer into one field. Returns True on success."""
    kind = f["kind"]
    try:
        if kind in ("text", "textarea"):
            if f.get("value"):
                return True  # already filled (e.g. by the site's own autofill)
            _loc(frame, f["id"]).fill(value, timeout=3000)
            return True
        if kind == "select":
            i = pick_option(f["options"], value)
            if i is None:
                return False
            _loc(frame, f["id"]).select_option(index=i, timeout=3000)
            return True
        if kind == "combobox":
            el = _loc(frame, f["id"])
            opts = frame.locator('[role="option"]:visible, [class*="select__option"]:visible')
            # First open it and look at every option (typing filters them, which hides
            # e.g. "I don't wish to answer" when the answer is "Decline to self-identify").
            el.click(timeout=3000)
            frame.wait_for_timeout(400)
            texts = opts.all_inner_texts()
            i = pick_option(texts, value)
            if i is None:
                el.fill(value, timeout=3000)  # search-as-you-type lists (locations, schools)
                frame.wait_for_timeout(900)
                texts = opts.all_inner_texts()
                i = pick_option(texts, value)
            if i is None and texts:
                # Location autocompletes: "Atlanta, GA" → "Atlanta, Georgia, United States".
                first_word = value.split(",")[0].strip().lower()
                if first_word and texts[0].lower().startswith(first_word):
                    i = 0
            if i is not None:
                opts.nth(i).click(timeout=3000)
                return True
            el.press("Escape")
            el.fill("", timeout=3000)
            return False
        if kind in ("radio", "checkbox", "buttons"):
            if f.get("checked"):
                return True
            i = pick_option(f["options"], value)
            if i is None:
                return False
            target = _loc(frame, f["ids"][i])
            if kind == "buttons":
                return safe_click(target)
            target.check(timeout=3000, force=True)
            return True
    except Exception as e:
        log.info("fill %s (%s) failed: %s", f.get("label"), kind, e)
    return False


def upload_files(frame, profile: dict, report: FillReport) -> None:
    for f in collect(frame):
        if f["kind"] != "file":
            continue
        label = f.get("label", "")
        path = profile.get("cover_letter_path") if COVER.search(label) else (
            profile.get("resume_path") if RESUME.search(label) else None)
        if path and path not in report.uploaded:
            try:
                _loc(frame, f["id"]).set_input_files(path, timeout=5000)
                report.uploaded.append(path)
            except Exception as e:
                report.errors.append(f"upload {path}: {e}")


def fill_frame(frame, profile: dict, report: FillReport) -> None:
    fields = [f for f in collect(frame) if f["kind"] != "file"]
    # Yes/No button groups are often backed by a hidden checkbox with the same question.
    button_labels = {f["label"] for f in fields if f["kind"] == "buttons"}
    fields = [f for f in fields if not (f["kind"] in ("checkbox", "radio") and f["label"] in button_labels)]
    for f in fields:
        label = f.get("label", "")
        value = answer_for(label, profile) or answer_for(f.get("name", ""), profile)
        if value and fill_field(frame, f, value):
            report.filled.append(label)
        elif not (f.get("value") or f.get("checked")) and not intentionally_blank(label, profile):
            f["frame"] = frame
            report.unfilled.append(f)


def fill_page(page, profile: dict) -> FillReport:
    """Fill the page and every same-page iframe (embedded Greenhouse forms live in one)."""
    report = FillReport()
    # Upload first: many ATSs parse the resume and re-render or pre-fill the form.
    for frame in page.frames:
        upload_files(frame, profile, report)
    if report.uploaded:
        page.wait_for_timeout(3000)
    for frame in page.frames:
        fill_frame(frame, profile, report)
    if report.unfilled:
        # Second pass: forms that re-render after resume parsing leave stale handles behind.
        page.wait_for_timeout(1500)
        retry = FillReport()
        done = set(report.filled)
        for frame in page.frames:
            fill_frame(frame, profile, retry)
        report.filled += [l for l in retry.filled if l not in done]
        report.unfilled = [f for f in retry.unfilled if f.get("label") not in done]
    return report


def flag_unfilled(report: FillReport) -> None:
    by_frame: dict = {}
    for f in report.unfilled:
        ids = f.get("ids") or [f.get("id")]
        by_frame.setdefault(f["frame"], []).extend(i for i in ids if i)
    for frame, ids in by_frame.items():
        try:
            frame.evaluate(_HIGHLIGHT_JS, ids)
        except Exception:
            pass


def banner(page, message: str) -> None:
    try:
        page.evaluate(_BANNER_JS, message)
    except Exception:
        pass

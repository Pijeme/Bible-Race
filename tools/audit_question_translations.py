"""Read-only comparison of quiz wording with the user's imported NIV/KJV Bible."""
import json
import copy
import hashlib
from pathlib import Path
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'data/question_sources/75b063a51807357ee3d3c396c98810e1d8475eb4'
WORDS=re.compile(r'\b(?:thou|thee|thy|thine|ye|hath|doth|saith|shalt|wilt|whosoever|begat|verily|cometh|unto|wherefore|hast|Holy Ghost|charity|candlestick|penny|pence|firmament|publican|shew|shewed|sheweth|spake|wist|giveth|loveth|maketh|redeemeth|hearken|wot|hither|hitherto|wheresoever|thereof|therein|herein|wherein|wherewith|whereunto|froward|begotten|comforter|God forbid|hateth|noteth|ignoreth|sayest|goeth|doeth|liveth|believeth|taketh|falleth|covereth|causeth|spoileth|bringeth|feareth)\b',re.I)


def words(text):
    return ' '.join(re.findall(r"[a-z0-9]+",text.casefold()))


def bible_lookup(path):
    verses={}
    with sqlite3.connect(f'file:{Path(path).as_posix()}?mode=ro',uri=True)as db:
        for version,book,ch,v,text in db.execute('''SELECT e.translation,b.name,v.chapter,v.verse,v.text
            FROM bible_verses v JOIN bible_editions e ON e.id=v.edition_id JOIN bible_books b ON b.id=v.book_id
            WHERE e.is_active=1 AND v.is_active=1 AND e.translation IN ('NIV','KJV')'''):
            verses[version,book.casefold(),ch,v]=text
    return verses


def verse_text(verses,reference,version):
    reference=reference.replace('The Acts','Acts').replace('Song of Solomon','Song of Songs')
    reference=re.sub(r'^Psalm ', 'Psalms ',reference)
    match=re.fullmatch(r'(.+?)\s+(\d+):(\d+)',reference)
    if not match:return ''
    book,ch,v=match.groups()
    return verses.get((version,book.casefold(),int(ch),int(v)),'')


def epub_verses(path,books):
    """Extract anchored Scripture text; omit headings, verse numbers and footnotes."""
    result={}
    with zipfile.ZipFile(path)as archive:
        for name in archive.namelist():
            if not re.fullmatch(r'OEBPS/hcp-nivtcr-\d+\.xhtml',name):continue
            root=ET.fromstring(archive.read(name))
            active=None
            def append(text):
                if active and text:result[active].append(text)
            def walk(el):
                nonlocal active
                tag=el.tag.rsplit('}',1)[-1]
                classes=set(el.get('class','').split())
                marker=re.fullmatch(r'v(\d{2})(\d{3})(\d{3})',el.get('id',''))
                if marker and 'ver' in classes:
                    book,ch,v=map(int,marker.groups())
                    active=('NIV',books[book].casefold(),ch,v)
                    if active in result:raise ValueError('Duplicate EPUB verse anchor: '+str(active))
                    result[active]=[]
                    return
                if tag=='head' or tag in ('h1','h2','h3','h4') or classes.intersection({'cn','ah','ahaft','bh','heb'}):
                    active=None;return
                if 'fnref' in classes:return
                append(el.text)
                for child in el:
                    walk(child);append(child.tail)
                if tag in ('p','div'):append(' ')
            walk(root)
    return {key:re.sub(r'\s+',' ',''.join(parts)).strip() for key,parts in result.items()}


def build_niv_candidate():
    bank=json.loads((SOURCE/'heavens_millionaire_questions.json').read_text(encoding='utf-8-sig'))
    overlay=json.loads((SOURCE/'heavens_millionaire_niv_replacements.json').read_text(encoding='utf-8-sig'))
    questions={q['id']:q for q in bank['questions']}
    for qid,replacement in overlay['replacements'].items():
        if qid not in questions:raise ValueError('Unknown upstream replacement: '+qid)
        questions[qid].update(replacement)
        bank.setdefault('repeat_keys_by_id',{})[qid]=['id:'+qid,'verse-location:'+replacement['source'].casefold()]
    original=json.loads((ROOT/'question bank.json').read_text(encoding='utf-8-sig'))
    old_questions={q['id']:q for q in original['questions']}
    comparison={'question_count':len(questions),'merged_questions_equal_before_update':questions==old_questions,
                'upstream_changed_ids':sorted(qid for qid,q in questions.items() if q!=old_questions.get(qid))}
    updates=[json.loads(line) for line in (ROOT/'data/question_sources/niv_editorial_updates.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    ids=[u['id'] for u in updates]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate editorial update ID')
    changes=[]
    for update in updates:
        q=questions[update['id']]
        before=copy.deepcopy(q)
        q['question']=update['q']
        q['options']=update.get('choices',[s.strip(' \u201c\u201d".?!') for s in q['options']])
        q['answer']=q['options'][q['correct_index']]
        q['bible_reference']=update['ref']
        q['translation']='NIV'
        q['explanation']=f"The correct answer is {q['answer']}. See {update['ref']} (NIV)."
        q['verification_status']='checked_against_supplied_niv_thompson_pending_independent_editorial_review'
        q['review']={'decision':'unreviewed','note':'Question and options adapted to NIV 2011; checked against the user-supplied Thompson Bible. This is not independent editorial verification.'}
        q.setdefault('source_detail',{})['bible_race_niv_adaptation']={
            'reference':update['ref'],'translation':'NIV 2011',
            'source':'User-supplied NIV Thompson Chain-Reference Bible; local Bible Study database, active NIV edition',
            'database_source_sha256':'6bd22a9b2d14c82314e205175aa826059cf716b87516a4c61e6308c51744ad2b',
            'epub_sha256':'fc914db830c319d0adddd12fcb18a3f5ad8f81fc3c3f81d87cb089d075c0f09c'}
        changes.append({'id':q['id'],'before':{k:before[k] for k in ('question','options','answer')},
                        'after':{k:q[k] for k in ('question','options','answer','bible_reference')}})
    bank['upstream_version']=bank['version']
    bank['version']='2026-11-27-bible-race-niv-thompson-1'
    bank['bible_race_update']={'repository':'https://github.com/Pijeme/district4-tool',
        'commit':SOURCE.name,'base_blob_sha':'ef0de99c1fa5aa6752d065082234cbc30f03851e',
        'overlay_blob_sha':'1c93d14c4cfeb892e9fcd80858dc35062033af4c','upstream_verse_replacements':len(overlay['replacements']),
        'niv_adaptations':len(updates),'style':'NIV-based questions and paraphrases; quoted wording checked against supplied NIV text.'}
    bank['question_count']=len(questions)
    candidate=ROOT/'data/question_sources/question_bank_niv_candidate.json'
    candidate.write_text(json.dumps(bank,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    report={'github_comparison':comparison,'update':bank['bible_race_update'],'changes':changes,
            'candidate_sha256':hashlib.sha256(candidate.read_bytes()).hexdigest()}
    (ROOT/'data/question_sources/niv_update_review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return candidate,report


def main():
    bible=Path(sys.argv[1])
    verses=bible_lookup(bible)
    if len(sys.argv)>2:
        with sqlite3.connect(f'file:{bible.as_posix()}?mode=ro',uri=True)as db:
            books=dict(db.execute('SELECT id,name FROM bible_books'))
        verses.update(epub_verses(Path(sys.argv[2]),books))
    bank=json.loads((ROOT/'question bank.json').read_text(encoding='utf-8-sig'))
    candidates=[]
    for q in bank['questions']:
        refs=q.get('source_detail',{}).get('scripture_verses',[])
        niv=' '.join(verse_text(verses,ref,'NIV') for ref in refs)
        kjv=' '.join(verse_text(verses,ref,'KJV') for ref in refs)
        fields={k:q[k] for k in ('question','options','answer','explanation') if WORDS.search(json.dumps(q.get(k,'')))}
        quoted=re.findall(r'[\u201c"]([^\u201d"]+)',q['question'])
        old_quotes=[]
        for quote in quoted:
            for chunk in re.split(r'\u2026|\.{3}|_{2,}',quote):
                normalized=words(chunk)
                if len(normalized.split())>=3 and normalized in words(kjv) and normalized not in words(niv):
                    old_quotes.append(chunk.strip())
        if not fields and not old_quotes:continue
        candidates.append({k:q.get(k) for k in ('id','stage','question','options','answer','source','source_book')} |
                          {'reason':list(fields),'kjv_only_quotes':old_quotes,'references':refs,
                           'niv':[{ 'reference':ref,'text':verse_text(verses,ref,'NIV')} for ref in refs]})
    (SOURCE/'translation_review_context.json').write_text(json.dumps(candidates,indent=2,ensure_ascii=False),encoding='utf-8')
    print('Translation candidates:',len(candidates))
    print('Missing NIV context:',[q['id'] for q in candidates if not any(v['text'] for v in q['niv'])])
    for q in candidates:
        print(q['id'],q['source'],q['question'])


if __name__=='__main__':main()

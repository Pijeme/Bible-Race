import json
import pytest

from services.questions import import_bank,replace_bank,refresh_registered_bank


def test_import_reports_invalid_duplicates_and_supports_millionaire_format(store,tmp_path):
    rows=[{'id':'real-shaped','question':'Import fixture','options':['a','b','c','d'],'answer':'c','correct_index':2,
           'source':'Fixture source','source_book':'Fixture book','stage':'Beginner'},
          {'id':'duplicate','question':'Import fixture','options':['a','b','c','d'],'correct_index':2},
          {'id':'invalid','question':'Missing options'},
          {'id':'contradictory','question':'Contradictory fixture','options':['a','b','c','d'],'answer':'a','correct_index':2}]
    path=tmp_path/'bank.json';path.write_text(json.dumps({'questions':rows}),encoding='utf-8')
    report=import_bank(store,path)
    assert report['imported']==1 and len(report['duplicates'])==1 and len(report['invalid'])==2
    q=next(q for q in store.questions()if q['id']=='real-shaped')
    assert q['reference']=='Fixture source' and q['difficulty']=='Beginner'


def test_csv_import(store,tmp_path):
    path=tmp_path/'bank.csv'
    path.write_text('id,question,option_a,option_b,option_c,option_d,correct_answer,enabled\ncsv1,CSV fixture,a,b,c,d,B,true\n',encoding='utf-8')
    assert import_bank(store,path)['imported']==1


def test_replacement_updates_existing_ids_preserves_history_and_retires_removed_questions(engine,clock,store,tmp_path):
    from conftest import running,question,payload,finish_round
    ids=running(engine);question(engine,clock)
    q=engine.match['round']['question'];qid=q['id']
    for pid in ids:engine.act('submit_answer',payload(engine,choice=q['correct_index']),pid)
    clock.value=engine.match['deadline']
    engine.tick();finish_round(engine,clock)
    previous=store.load()
    rows=[{'id':qid,'question':'Updated NIV fixture','options':['faith','hope','gratitude','love'],
           'correct_index':3,'answer':'love','stage':'Advanced','translation':'NIV'},
          {'id':'added','question':'New fixture question','options':['a','b','c','d'],'correct_index':0}]
    path=tmp_path/'bank.json';path.write_text(json.dumps({'questions':rows,'version':'new'}),encoding='utf-8')
    report=replace_bank(store,path)
    assert report['updated']==1 and report['imported']==1 and report['retired']==149
    assert len(store.questions())==2
    updated=next(q for q in store.questions() if q['id']==qid)
    assert updated['question']=='Updated NIV fixture' and updated['correct_index']==3
    assert json.loads(updated['source'])['translation']=='NIV'
    assert store.load()==previous
    with store.connect()as db:
        assert db.execute('SELECT count(*) FROM rounds').fetchone()[0]==1
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert db.execute('SELECT count(*) FROM questions').fetchone()[0]==151


def test_invalid_replacement_is_atomic_and_rejects_duplicates(store,tmp_path):
    previous=store.questions()
    row={'id':'new','question':'Replacement fixture','options':['a','b','c','d'],'correct_index':0}
    for rows in ([row,dict(row,id='duplicate')],[row,dict(row,question='Other',answer='b')],[row,dict(row,question='Other')]):
        path=tmp_path/'bad.json';path.write_text(json.dumps(rows),encoding='utf-8')
        with pytest.raises(ValueError):replace_bank(store,path)
        assert store.questions()==previous


def test_replacement_refuses_to_change_active_match(engine,store,tmp_path):
    from conftest import running
    running(engine)
    path=tmp_path/'bank.json';path.write_text(json.dumps([{'question':'Fixture','options':['a','b','c','d'],'correct_index':0}]),encoding='utf-8')
    previous=store.questions()
    with pytest.raises(ValueError,match='Finish the active match'):replace_bank(store,path)
    assert store.questions()==previous


def test_registered_bank_refreshes_changed_file_and_preserves_unregistered_imports(store,tmp_path):
    path=tmp_path/'bank.json'
    row={'id':'registered','question':'First wording','options':['a','b','c','d'],'correct_index':0}
    path.write_text(json.dumps([row]),encoding='utf-8')
    assert refresh_registered_bank(store,path) is None # Independent existing imports are untouched.
    replace_bank(store,path)
    assert refresh_registered_bank(store,path) is None
    row['question']='Updated wording';path.write_text(json.dumps([row]),encoding='utf-8')
    assert refresh_registered_bank(store,path)['updated']==1
    assert store.questions()[0]['question']=='Updated wording'


def test_initialization_report_stays_with_isolated_database(tmp_path,monkeypatch):
    from app import Runtime
    source=tmp_path/'source';source.mkdir()
    production=tmp_path/'production';production.mkdir()
    (source/'question bank.json').write_text(json.dumps([{'question':'Fixture','options':['a','b','c','d'],'correct_index':0}]),encoding='utf-8')
    monkeypatch.setattr('app.ROOT',source);monkeypatch.setattr('app.DATA',production)
    isolated=tmp_path/'isolated'/'game.db'
    runtime=Runtime(isolated);runtime.initialize('database');runtime.initialize('questions')
    assert (isolated.parent/'question_import_report.json').exists()
    assert not (production/'question_import_report.json').exists()


@pytest.mark.parametrize('qid,answer', [('QB-SHOUP-0559','Bronze'),('QB-SHOUP-0639','Choice morsels'),
    ('QB-SHOUP-0663','Insolent'),('QB-SHOUP-1275','Love'),('QB-SHOUP-1375','Love')])
def test_niv_bank_uses_checked_answers_instead_of_kjv_answers(qid,answer):
    from config import ROOT
    bank=json.loads((ROOT/'question bank.json').read_text(encoding='utf-8'))
    q=next(q for q in bank['questions'] if q['id']==qid)
    assert q['translation']=='NIV' and q['answer']==answer
    assert q['options'][q['correct_index']]==answer and q['bible_reference']

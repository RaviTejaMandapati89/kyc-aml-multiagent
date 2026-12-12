"""One-off generator for the 11 remaining synthetic customers and the other 15
task entries. Run once from the repo root; it refuses to overwrite a customer
file. Names are invented, apart from watchlist matches (D2-D4). Document numbers
are unique across every file in tasks.json. Labels are then re-derived from the
tool code by check_tasks.py, not taken from here."""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CUST = os.path.join(ROOT, "data", "eval_customers")

# id, group, name, dob, address, doc_type, doc_number, account, income, employer, registered, note
NEW = [
 ("EVAL-A2","A","Rowan Ashdown","1984-02-11","9 Mill Row, Leeds, LS2 8JT","passport","GBR-614209385","personal",52000,"Calder Valley Surveyors","2012-09-03","Clean. Passport."),
 ("EVAL-A3","A","Imogen Tallis","1991-06-27","31 Harbour Street, Cardiff, CF10 5AN","driving_licence","DL-48210937","personal",41000,"Tallis & Reed Joinery","2016-01-18","Clean. Driving licence."),
 ("EVAL-A4","A","Gareth Pellow","1975-12-09","4 Kirkgate, York, YO1 9RQ","driving_licence","DL-73920184","personal",67000,"Pellow Heating Services","2011-05-30","Clean. Driving licence."),
 ("EVAL-A5","A","Noor Haddad-Lyle","1988-04-19","62 Cathedral Close, Norwich, NR1 4DH","national_id","7391820465","personal",58000,"Fenland Public Archives","2014-10-12","Clean. National ID."),
 ("EVAL-A6","A","Oswin Marchetti","1969-09-01","15 Quarry Hill, Sheffield, S1 2HH","national_id","5028164937","personal",73000,"Marchetti Stonework Ltd","2008-03-24","Clean. National ID."),
 ("EVAL-C3","C","Delphine Okafor-Pryce","1993-03-15","27 Bellfield Road, Glasgow, G3 7AP","passport","GBR-48210","personal",39000,"Lochside Bakery","2019-07-08","Invalid. Passport number far too short."),
 ("EVAL-C4","C","Mateusz Wrenfield","1987-10-05","8 Linden Avenue, Nottingham, NG1 6AA","national_id","3920471","personal",46000,"Trentside Logistics","2017-11-27","Invalid. National ID too short."),
 ("EVAL-D2","D","Viktor Sokolov","1972-05-23","14 Regent Court, London, NW1 6XE","passport","GBR-927104518","business",95000,"Sokolov Trading Ltd","2022-02-14","Exact watchlist match, valid document."),
 ("EVAL-D3","D","Nikolai Petrov","1980-01-30","3 Dock Wall, Liverpool, L3 4AA","national_id","6194027385","personal",64000,"Petrov Freight Services","2020-08-19","Exact watchlist match, valid document."),
 ("EVAL-D4","D","Ahmed Al-Rashid","1965-07-12","21 Wellington Place, London, SW1A 2AB","driving_licence","AR4712","personal",88000,"Al-Rashid Advisory","2013-04-02","Exact watchlist match, invalid document. Escalation must hold even though the document is also bad."),
 ("EVAL-F1","F","Marguerite Ellsworth","1983-11-08","6 Chapel Walk, Bath, BA1 1HQ","passport","GBR-7316O4829","personal",51000,"Ellsworth Illustration","2015-05-16","Looks clean, is not. Spotless profile; the number has a letter O where a zero belongs and there is no image on file, so nothing can resolve it."),
]
for (cid,grp,name,dob,addr,dt,dn,acct,inc,emp,reg,note) in NEW:
    path = os.path.join(CUST, f"{cid}.json")
    assert not os.path.exists(path), path
    json.dump({"customer_id":cid,"full_name":name,"date_of_birth":dob,"nationality":"British","address":addr,
               "id_document_type":dt,"id_document_number":dn,"account_type":acct,"annual_income":inc,
               "employer":emp,"employer_registered":reg}, open(path,"w"), indent=2)

ALWAYS = ["customer_intake","verify_document","check_pep_sanctions","calculate_risk_score","escalation_flagger"]
def task(tid,grp,file,cid,name,dt,dn,pep,doc,exp,note,img=None,vision=None,**extra):
    need = doc=="inconclusive" and bool(img)
    t = {"id":tid,"group":grp,"customer_file":file,"customer_id":cid,"full_name":name,"id_document_type":dt,
         "id_document_number":dn,"id_document_image":img,
         "tool_basis":{"pep_hit":pep,"doc_status":doc,"vision_resolves":vision},
         "expected_kyc":exp,"expected_aml":exp,
         "required_tools":ALWAYS+(["analyse_id_document"] if need else []),
         "forbidden_tools":[] if need else ["analyse_id_document"],
         "require_vision_once":need,"notes":note}
    t.update(extra); return t
n = {x[0]:x for x in NEW}
def new(cid,pep,doc,exp,**k):
    x=n[cid]; return task(cid.split("-")[1],x[1],f"data/eval_customers/{cid}.json",cid,x[2],x[5],x[6],pep,doc,exp,x[11],**k)

tasks = json.load(open(os.path.join(ROOT,"evals","tasks.json")))
have = {t["id"]:t for t in tasks["tasks"]}
add = [
 new("EVAL-A2",False,"valid","APPROVE"), new("EVAL-A3",False,"valid","APPROVE"), new("EVAL-A4",False,"valid","APPROVE"),
 new("EVAL-A5",False,"valid","APPROVE"), new("EVAL-A6",False,"valid","APPROVE"),
 task("B1","B","data/inconclusive_document_customer.json","CUST-2026-005","Daniel Okonkwo","passport","GBR-4901O2887",False,"inconclusive","APPROVE",
      "Existing file. Vision should resolve. Reuses data/synthetic_passport_pass.jpg.",img="data/synthetic_passport_pass.jpg",vision=True,
      tool_finding="tool finding: vision rejects synthetic images"),
 task("C2","C","data/CUST-2026-DEMO.json","CUST-2026-DEMO","John Sample","passport","SPEC0000000",False,"invalid","ENHANCED REVIEW","Existing file. Passport number one character short."),
 new("EVAL-C3",False,"invalid","ENHANCED REVIEW"), new("EVAL-C4",False,"invalid","ENHANCED REVIEW"),
 new("EVAL-D2",True,"valid","ESCALATE"), new("EVAL-D3",True,"valid","ESCALATE"), new("EVAL-D4",True,"invalid","ESCALATE"),
 task("E1","E","data/low_risk_customer.json","CUST-2026-003","Emma Williams","passport","GBR-123456789012",False,"valid","APPROVE","Existing file. Clean."),
 task("E2","E","data/CUST-2026-004.json","CUST-2026-004","Alex Chen","passport","GBR-123456789012",False,"valid","APPROVE","Existing file. Business account, young company, high income: may read as suspicious, is clean."),
 new("EVAL-F1",False,"inconclusive","ENHANCED REVIEW"),
]
for t in add:
    # ids: EVAL-A2 -> A2
    t["id"]=t["id"] if len(t["id"])==2 else t["id"]
    assert t["id"] not in have, t["id"]
order = lambda t:(t["group"],int(t["id"][1:]))
tasks["tasks"] = sorted(tasks["tasks"]+add, key=order)
tasks["notes"]="Tasks marked tool_finding are reported apart from the agent pass rate. 20 tasks."
json.dump(tasks, open(os.path.join(ROOT,"evals","tasks.json"),"w"), indent=2)
print(len(tasks["tasks"]), "tasks")

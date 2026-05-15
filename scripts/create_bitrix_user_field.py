import os, sys, requests
from dotenv import load_dotenv
load_dotenv()
webhook=os.getenv('BITRIX_WEBHOOK_URL') or (sys.argv[1] if len(sys.argv)>1 else '')
if not webhook:
    print('Set BITRIX_WEBHOOK_URL in .env or pass as argument'); raise SystemExit(1)
webhook=webhook.rstrip('/')+'/'
payload={'fields': {'FIELD_NAME':'UF_USR_TELEGRAM_USERNAME','USER_TYPE_ID':'string','XML_ID':'UF_USR_TELEGRAM_USERNAME','EDIT_FORM_LABEL':{'ru':'Telegram username','en':'Telegram username'},'LIST_COLUMN_LABEL':{'ru':'Telegram username','en':'Telegram username'},'LIST_FILTER_LABEL':{'ru':'Telegram username','en':'Telegram username'},'SHOW_IN_LIST':'Y','EDIT_IN_LIST':'Y'}}
for method in ['user.userfield.add','userfieldconfig.add']:
    try:
        if method=='userfieldconfig.add':
            payload2={'moduleId':'main','field': {'entityId':'USER','fieldName':'UF_USR_TELEGRAM_USERNAME','userTypeId':'string','xmlId':'UF_USR_TELEGRAM_USERNAME','editFormLabel':{'ru':'Telegram username','en':'Telegram username'},'listColumnLabel':{'ru':'Telegram username','en':'Telegram username'},'listFilterLabel':{'ru':'Telegram username','en':'Telegram username'},'showInList':'Y','editInList':'Y'}}
            r=requests.post(webhook+method+'.json',json=payload2,timeout=30)
        else:
            r=requests.post(webhook+method+'.json',json=payload,timeout=30)
        print(method, r.status_code, r.text[:1000])
    except Exception as e: print(method, e)

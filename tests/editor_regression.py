"""Run with python tests/editor_regression.py -v. Requires Playwright and Chromium."""
import copy
import json
import os
import shutil
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


class AppHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        files = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/index.html": ("index.html", "text/html; charset=utf-8"),
            "/sw.js": ("sw.js", "application/javascript"),
            "/manifest.json": ("manifest.json", "application/json"),
        }
        if self.path == "/empty":
            self.send_response(200)
            self.end_headers()
        elif self.path in files:
            name, mime = files[self.path]
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.end_headers()
            self.wfile.write((ROOT / name).read_bytes())
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


class EditorRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = ThreadingHTTPServer(("127.0.0.1", 0), AppHandler)
        cls.url = f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH") or shutil.which("chromium")
        )
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context()
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.set_default_timeout(5000)
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.el = self.page.locator

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def start(self):
        self.page.goto(self.url)
        expect(self.el("#storageStatus")).to_have_text("本地数据库已就绪")

    def nav(self, name):
        self.el(f'[data-page="{name}"]').click()

    def field(self, name):
        return self.el(f'#editForm [name="{name}"]')

    def create_account(self, name):
        self.nav("accounts")
        self.el("#newAccount").click()
        self.el("#accountName").fill(name)
        self.el('#accountForm [type="submit"]').click()
        # Select by label, then use the stored id for rapid switching below.
        self.el("#accountSelect").select_option(label=name)
        return self.el("#accountSelect").input_value()

    def save(self):
        self.el('#editForm [type="submit"]').click()
        expect(self.el("#modal")).to_be_hidden()

    def close_draft(self):
        self.el("#cancelEdit").click()
        expect(self.el("#modal")).to_be_hidden()

    def create_record(self, page, fields):
        self.nav(page)
        self.el("#quickAdd").click()
        for name, value in fields.items():
            self.field(name).fill(value)
        self.save()

    def edit_article(self):
        self.nav("articles")
        self.el("#articleList [data-edit]").click()
        expect(self.el("#modal")).to_be_visible()

    def article_with_history(self):
        self.create_record("articles", {"title": "虚构文章", "body": "虚构初稿"})
        self.edit_article()
        self.field("body").fill("虚构定稿")
        self.save()
        self.edit_article()

    def preview(self):
        details = self.el("details").filter(has=self.el("#versionList"))
        if details.get_attribute("open") is None:
            details.locator("summary").click()
        self.el("[data-preview-version]").first.click()
        expect(self.el("#previewBody")).to_have_text("虚构初稿")

    def snapshot(self):
        # Independent reads of the real test database, including committed records and drafts.
        return self.page.evaluate("""async () => {
          const open = indexedDB.open('shijian-local-v1');
          const database = await new Promise(resolve => open.onsuccess = () => resolve(open.result));
          const names = ['accounts', 'records', 'drafts', 'versions', 'events'];
          const tx = database.transaction(names);
          const rows = await Promise.all(names.map(name => new Promise(resolve => {
            const query = tx.objectStore(name).getAll();
            query.onsuccess = () => resolve(query.result);
          })));
          database.close();
          return Object.fromEntries(names.map((name,i) => [name,rows[i]]));
        }""")

    def test_repeated_account_switch_scopes_views_and_editor(self):
        self.start()
        a = self.create_account("虚构 A")
        date = self.page.evaluate("dateKey(new Date())")
        self.create_record("ideas", {"title": "仅A灵感", "body": "仅A灵感正文"})
        self.create_record("topics", {"title": "仅A选题", "plannedDate": date})
        self.create_record("library", {"title": "仅A素材", "note": "仅A摘录"})
        self.article_with_history()
        self.field("body").fill("仅A编辑草稿")
        self.close_draft()
        self.el("#newArticle").click()
        self.field("title").fill("仅A新建草稿")
        self.close_draft()
        b = self.create_account("虚构 B")
        # A UI-only filter would still load other accounts' content into this tab.
        self.page.evaluate("""() => {
          window.fullContentReads=[];
          const getAll=IDBObjectStore.prototype.getAll;
          IDBObjectStore.prototype.getAll=function(...args){
            if(this.name!=='accounts')window.fullContentReads.push(this.name);
            return getAll.apply(this,args);
          };
        }""")
        for _ in range(2):
            self.el("#accountSelect").select_option(value=a)
            self.nav("home")
            expect(self.el("#recentIdeas")).to_contain_text("仅A灵感")
            self.el("#randomIdea").click()
            expect(self.el("#randomBox")).to_contain_text("仅A灵感正文")
            for counter in ("ideaCount", "topicCount", "draftCount", "materialCount"):
                expect(self.el("#"+counter)).to_have_text("1")
            self.edit_article()
            expect(self.field("body")).to_have_value("仅A编辑草稿")
            expect(self.el("#articleTimeline")).to_contain_text("作品创建")
            self.preview()
            self.close_draft()
            self.nav("ideas")
            self.el("#ideaSearch").fill("仅A")
            self.el("#accountSelect").select_option(value=b)
            expect(self.el("#ideaSearch")).to_have_value("")
            for counter in ("ideaCount", "topicCount", "draftCount", "materialCount"):
                expect(self.el("#"+counter)).to_have_text("0")
            for area in ("randomBox", "recentIdeas", "recentArticles", "recentTopics",
                         "ideaList", "topicList", "articleList", "materialList", "calendarGrid", "formFields"):
                expect(self.el("#"+area)).not_to_contain_text("仅A")
                expect(self.el("#"+area)).not_to_contain_text("虚构文章")
            self.nav("home")
            self.el("#randomIdea").click()
            expect(self.el("#randomBox")).to_contain_text("还没有灵感")
            self.nav("articles")
            self.el("#newArticle").click()
            expect(self.field("title")).to_have_value("")
            expect(self.field("body")).to_have_value("")
            expect(self.el("#linkedIdeas input, [data-preview-version], #articleTimeline .timeline-item")).to_have_count(0)
            expect(self.field("topicId").locator("option")).to_have_count(1)
            self.close_draft()

        # An open started immediately before switching must never reopen A's editor in B.
        self.el("#accountSelect").select_option(value=a)
        expect(self.el("#articleList [data-edit]")).to_have_count(1)
        self.page.evaluate("""b => {
          document.querySelector('#articleList [data-edit]').click();
          const select = document.querySelector('#accountSelect');
          select.value=b; select.dispatchEvent(new Event('change'));
        }""", b)
        self.nav("articles")
        self.el("#newArticle").click()
        expect(self.field("body")).to_have_value("")
        expect(self.el("[data-preview-version]")).to_have_count(0)
        self.close_draft()
        self.nav("library")
        with self.page.expect_download() as md:
            self.el("#exportMarkdown").click()
        self.assertEqual(Path(md.value.path()).read_text(), "")
        self.assertEqual(self.page.evaluate("window.fullContentReads"), [])
        with self.page.expect_download() as backup:
            self.el("#exportData").click()
        payload = json.loads(Path(backup.value.path()).read_text())
        self.assertEqual({row["accountId"] for row in payload["records"]}, {a})
        self.assertEqual(len(payload["records"]), 4)

    def test_preview_return_close_and_explicit_restore(self):
        self.start()
        self.article_with_history()
        self.field("title").fill("虚构未提交标题")
        self.field("body").fill("虚构未提交正文")
        self.field("tags").fill("虚构标签")
        self.preview()
        self.el("#backToDraft").click()
        expect(self.field("tags")).to_be_focused()
        expect(self.field("body")).to_have_value("虚构未提交正文")
        expect(self.field("title")).to_have_value("虚构未提交标题")
        expect(self.field("tags")).to_have_value("虚构标签")
        self.preview()
        self.close_draft()
        self.page.reload()
        self.edit_article()
        expect(self.field("body")).to_have_value("虚构未提交正文")
        self.preview()
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        self.el("#restoreVersion").click()
        expect(self.field("body")).to_have_value("虚构未提交正文")
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el("#restoreVersion").click()
        expect(self.field("body")).to_have_value("虚构初稿")
        self.assertEqual(self.snapshot()["records"][0]["body"], "虚构定稿")
        self.save()
        self.assertEqual(self.snapshot()["records"][0]["body"], "虚构初稿")

    def test_failed_writes_keep_editor_and_allow_retry(self):
        self.start()
        self.article_with_history()
        self.field("body").fill("已暂存的虚构文字")
        expect(self.el("#autosaveStatus")).to_contain_text("已自动保存")
        before = self.snapshot()
        # Abort after a real IndexedDB put succeeds, before its transaction commits.
        self.page.evaluate("""() => {
          window.failStore='drafts';
          const put=IDBObjectStore.prototype.put;
          IDBObjectStore.prototype.put=function(...args){
            const request=put.apply(this,args);
            if(this.name===window.failStore)
              request.addEventListener('success',()=>this.transaction.abort(),{once:true});
            return request;
          };
        }""")
        self.field("body").fill("失败后必须保留的虚构文字")
        expect(self.el("#autosaveStatus")).to_contain_text("自动保存失败")
        self.el("#cancelEdit").click()
        expect(self.el("#autosaveStatus")).to_contain_text("暂存失败")
        expect(self.el("#modal")).to_be_visible()
        self.preview()
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el("#restoreVersion").click()
        expect(self.el("#autosaveStatus")).to_contain_text("恢复失败")
        expect(self.field("body")).to_have_value("失败后必须保留的虚构文字")
        self.el("#backToDraft").click()
        self.page.evaluate("window.failStore='events'")
        self.el('#editForm [type="submit"]').click()
        expect(self.el("#autosaveStatus")).to_contain_text("保存失败")
        expect(self.field("body")).to_have_value("失败后必须保留的虚构文字")
        self.assertEqual(self.snapshot(), before)
        self.page.evaluate("window.failStore=null")
        self.close_draft()
        self.edit_article()
        expect(self.field("body")).to_have_value("失败后必须保留的虚构文字")
        self.save()
        after = self.snapshot()
        self.assertEqual(after["records"][0]["body"], "失败后必须保留的虚构文字")
        self.assertEqual(len(after["versions"]), len(before["versions"])+1)

    def test_quick_reload_and_prefill_keep_existing_draft(self):
        self.start()
        self.create_record("topics", {"title": "虚构来源", "angle": "虚构切入点"})
        self.nav("topics")
        self.el("#topicList [data-create-article-from-topic]").click()
        expect(self.field("title")).to_have_value("虚构来源")
        self.field("title").fill("暂存的虚构文章")
        self.field("body").fill("刷新前最后一笔")
        self.page.reload()
        self.nav("topics")
        self.el("#topicList [data-create-article-from-topic]").click()
        expect(self.field("title")).to_have_value("暂存的虚构文章")
        expect(self.field("body")).to_have_value("刷新前最后一笔")
        self.close_draft()
        self.nav("calendar")
        self.el("#calendarAddType").select_option("article")
        self.el("[data-calendar-add]").first.click()
        expect(self.field("publishDate")).to_have_value("")
        expect(self.field("body")).to_have_value("刷新前最后一笔")

    def test_stale_editor_cannot_overwrite_another_accounts_record(self):
        self.start()
        a = self.create_account("虚构 A")
        b = self.create_account("虚构 B")
        self.el("#accountSelect").select_option(a)
        self.article_with_history()
        self.field("body").fill("A 正在编辑的虚构草稿")
        original = self.snapshot()["records"][0]

        # Simulate a pre-upgrade tab changing ownership. The safe importer now blocks this.
        peer = self.context.new_page()
        peer.goto(self.url)
        expect(peer.locator("#storageStatus")).to_have_text("本地数据库已就绪")
        peer.evaluate("""row => writeStores(['records','versions'],tx=>{
          tx.objectStore('records').put(row);
          tx.objectStore('versions').add({id:'imported-v',articleId:row.id,accountId:row.accountId,
                                         body:'B 导入的旧版',createdAt:'2025-02-01'});
        })""", {**original, "accountId": b, "body": "B 新导入的虚构正文"})
        self.el('#editForm [type="submit"]').click()
        expect(self.el("#autosaveStatus")).to_contain_text("保存失败")
        expect(self.field("body")).to_have_value("A 正在编辑的虚构草稿")
        self.assertEqual(self.snapshot()["records"][0]["accountId"], b)
        self.close_draft()
        self.el("#accountSelect").select_option(b)
        self.edit_article()
        expect(self.field("body")).to_have_value("B 新导入的虚构正文")
        expect(self.el("[data-preview-version]")).to_have_count(1)
        expect(self.el("#articleTimeline .timeline-item")).to_have_count(0)
        self.el("details").filter(has=self.el("#versionList")).locator("summary").click()
        self.el("[data-preview-version]").click()
        expect(self.el("#previewBody")).to_have_text("B 导入的旧版")

    def backup_fixture(self):
        return {
            "app": "拾间", "version": 5,
            "accounts": [{"id": "qa", "name": "虚构账号"}],
            "records": [
                {"id": "idea", "accountId": "qa", "type": "idea", "title": "虚构灵感"},
                {"id": "topic", "accountId": "qa", "type": "topic", "title": "虚构选题",
                 "linkedIdeaIds": ["idea"], "articleId": "article"},
                {"id": "article", "accountId": "qa", "type": "article", "title": "虚构文章",
                 "body": "虚构正文", "topicId": "topic"},
            ],
            "drafts": [{"key": "edit:qa:article", "accountId": "qa", "type": "article",
                        "fields": {"body": "虚构草稿", "topicId": "topic"}}],
            "versions": [{"id": "v", "articleId": "article", "accountId": "qa", "title": "虚构旧稿",
                          "body": "旧正文", "createdAt": "2026-01-01"}],
            "events": [{"id": "e", "articleId": "article", "accountId": "qa",
                        "title": "虚构创建", "createdAt": "2026-01-01"}],
        }

    def select_backup(self, data):
        self.nav("library")
        raw = data if isinstance(data, str) else json.dumps(data)
        self.el("#importFile").set_input_files({
            "name": "synthetic.json", "mimeType": "application/json", "buffer": raw.encode(),
        })
        expect(self.el("#backupSummary")).not_to_have_text("正在检查备份…")

    def confirm_backup(self):
        self.el("#backupConfirm").click()
        expect(self.el("#backupSummary")).to_contain_text("导入完成")

    def test_backup_roundtrip_and_duplicate_keys(self):
        self.start()
        data = self.backup_fixture()
        before = self.snapshot()
        self.select_backup(data)
        expect(self.el("#backupSummary")).to_contain_text("可新增 7")
        self.assertEqual(self.snapshot(), before)
        self.el("#backupCancel").click()
        self.assertEqual(self.snapshot(), before)
        self.select_backup(data)
        self.confirm_backup()
        saved = self.snapshot()
        for table, rows in data.items():
            if table in saved:
                for row in rows:
                    self.assertIn(row, saved[table])
        expect(self.el("#accountSelect")).to_have_value("default")
        self.el("#accountSelect").select_option("qa")
        self.edit_article()
        expect(self.field("body")).to_have_value("虚构草稿")
        expect(self.field("topicId")).to_have_value("topic")
        expect(self.el("[data-preview-version]")).to_have_count(1)
        expect(self.el("#articleTimeline")).to_contain_text("虚构创建")
        self.close_draft()
        self.nav("library")
        with self.page.expect_download() as download:
            self.el("#exportData").click()
        self.select_backup(json.loads(Path(download.value.path()).read_text()))
        expect(self.el("#backupSummary")).to_contain_text("可新增 0 · 重复 8")
        self.confirm_backup()
        self.assertEqual(self.snapshot(), saved)
        data["drafts"][0]["fields"] = {"topicId": "topic", "body": "虚构草稿"}
        data["records"].append(dict(reversed(list(data["records"][0].items()))))
        self.select_backup(data)
        expect(self.el("#backupSummary")).to_contain_text("重复 8")
        self.confirm_backup()
        self.assertEqual(self.snapshot(), saved)
        expect(self.el("#accountSelect")).to_have_value("qa")

    def test_backup_conflicts_in_every_store_and_cross_account(self):
        self.start()
        data = self.backup_fixture()
        self.select_backup(data)
        self.confirm_backup()
        before = self.snapshot()
        for table, field in [("accounts", "name"), ("records", "body"), ("drafts", "fields"),
                             ("versions", "body"), ("events", "title"), ("records", "accountId")]:
            with self.subTest(table=table, field=field):
                changed = copy.deepcopy(data)
                row = changed[table][-1]
                row[field] = {"body": "其他草稿"} if field == "fields" else "其他文字"
                if field == "accountId":
                    row[field] = "default"
                    row.pop("topicId")
                changed["accounts"].append({"id": "extra", "name": "本批应阻止"})
                self.select_backup(changed)
                expect(self.el("#backupSummary")).to_contain_text("冲突 1")
                expect(self.el("#backupConfirm")).to_be_disabled()
                self.assertEqual(self.snapshot(), before)

    def test_backup_invalid_rows_relationships_and_formats(self):
        self.start()
        before = self.snapshot()
        data = self.backup_fixture()
        cases = ["{", [], {**data, "version": 6}, {**data, "version": 1}, {**data, "unknown": []}, {**data, "versions": {}},
                 {k: v for k, v in data.items() if k != "events"},
                 {**data, "drafts": [{"id": "wrong-key"}]},
                 {**data, "records": [{"id": "z", "type": "article"}]},
                 {**data, "versions": [{**data["versions"][0], "accountId": "default"}]},
                 {**data, "records": [{**data["records"][2], "topicId": "missing"}]},
                 {**data, "events": [{**data["events"][0], "articleId": "idea"}]},
                 {**data, "accounts": data["accounts"]+[{"id": "qa", "name": "冲突账号"}]}]
        for i, payload in enumerate(cases):
            with self.subTest(case=i):
                self.select_backup(payload)
                expect(self.el("#backupConfirm")).to_be_disabled()
                expect(self.el("#backupReasons")).not_to_be_empty()
                self.assertEqual(self.snapshot(), before)

    def test_backup_reads_historical_formats(self):
        self.start()
        for version in range(1, 6):
            data = self.backup_fixture()
            data["version"] = version
            if version < 5:
                del data["accounts"]
                for table in ("records", "drafts", "versions", "events"):
                    for row in data[table]:
                        row.pop("accountId")
                data["drafts"][0]["key"] = "edit:article"
            for table, since in [("drafts", 2), ("versions", 3), ("events", 4)]:
                if version < since:
                    del data[table]
            if version == 5:
                # Pre-v6 exports have article-owned history without accountId.
                data["accounts"] = self.snapshot()["accounts"]
                for row in data["records"]+data["drafts"]:
                    row["accountId"] = "default"
                data["drafts"][0]["key"] = "edit:article"
                for row in data["versions"]+data["events"]:
                    row.pop("accountId")
            self.select_backup(data)
            self.confirm_backup()
            snapshot = self.snapshot()
            for table in ("records", "drafts", "versions", "events"):
                self.assertEqual(len(snapshot[table]), len(data.get(table, [])))
                self.assertTrue(all(row["accountId"] == "default" for row in snapshot[table]))
        del data["version"]
        self.select_backup(data)
        expect(self.el("#backupTotals")).to_contain_text("v5（按数据表识别）")
        self.confirm_backup()
        self.assertEqual(self.snapshot(), snapshot)

    def test_backup_late_abort_rolls_back_all_five_stores(self):
        self.start()
        before = self.snapshot()
        self.select_backup(self.backup_fixture())
        self.page.evaluate("""() => {
          const add=IDBObjectStore.prototype.add;
          IDBObjectStore.prototype.add=function(...args){
            const req=add.apply(this,args);
            // The second native add fails with ConstraintError after earlier stores wrote.
            if(this.name==='events')return add.apply(this,args);
            return req;
          };
        }""")
        self.el("#backupConfirm").click()
        expect(self.el("#backupReasons")).to_contain_text("整批未写入")
        self.assertEqual(self.snapshot(), before)

    def test_backup_rechecks_preview_after_other_tab_writes(self):
        self.start()
        self.select_backup(self.backup_fixture())
        peer = self.context.new_page()
        peer.goto(self.url)
        expect(peer.locator("#storageStatus")).to_have_text("本地数据库已就绪")
        peer.evaluate("""() => writeStores(['records'],tx=>tx.objectStore('records').add({
            id:'article',type:'article',accountId:'default',title:'另一页最新文章',body:'保留原文'
        }))""")
        before = self.snapshot()
        self.el("#backupConfirm").click()
        expect(self.el("#backupSummary")).to_contain_text("冲突 1")
        expect(self.el("#backupConfirm")).to_be_disabled()
        self.assertEqual(self.snapshot(), before)

    def test_v5_upgrade_preserves_old_drafts_history_and_ownership(self):
        self.page.goto(self.url+"/empty")
        self.page.evaluate("""() => new Promise(resolve=>{
          const open=indexedDB.open('shijian-local-v1',5);
          open.onupgradeneeded=()=>{
            const db=open.result;
            for(const name of ['records','accounts','drafts','versions','events'])
              db.createObjectStore(name,{keyPath:name==='drafts'?'key':'id'});
            const store=name=>open.transaction.objectStore(name);
            store('accounts').put({id:'a',name:'虚构 A'});
            store('accounts').put({id:'b',name:'虚构 B'});
            store('records').put({id:'old',type:'idea',title:'虚构旧账号灵感'});
            store('records').put({id:'story',accountId:'a',type:'article',title:'虚构旧文'});
            store('drafts').put({key:'new:idea',type:'idea',fields:{title:'虚构默认旧草稿'}});
            store('drafts').put({key:'edit:story',type:'article',accountId:'a',fields:{body:'虚构旧草稿'}});
            store('versions').put({id:'v',articleId:'story',body:'虚构旧版本',createdAt:'2025-01-01'});
            store('events').put({id:'e',articleId:'story',title:'虚构旧事件',createdAt:'2025-01-01'});
            store('versions').put({id:'other',articleId:'story',accountId:'b',body:'异账号历史',createdAt:'2025-01-02'});
          };
          open.onsuccess=()=>{open.result.close();resolve()};
        })""")
        self.start()
        expect(self.el("#recentIdeas")).to_contain_text("虚构旧账号灵感")
        self.el("#quickAdd").click()
        expect(self.field("title")).to_have_value("虚构默认旧草稿")
        self.close_draft()
        self.el("#accountSelect").select_option("a")
        self.edit_article()
        expect(self.field("body")).to_have_value("虚构旧草稿")
        expect(self.el("#articleTimeline")).to_contain_text("虚构旧事件")
        expect(self.el("[data-preview-version]")).to_have_count(1)
        self.el("details").filter(has=self.el("#versionList")).locator("summary").click()
        self.el("[data-preview-version]").click()
        expect(self.el("#previewBody")).to_have_text("虚构旧版本")
        self.field("body").fill("虚构升级后文字")
        self.close_draft()
        self.el("#accountSelect").select_option("b")
        expect(self.el("#articleList [data-edit]")).to_have_count(0)
        self.el("#newArticle").click()
        expect(self.field("body")).to_have_value("")
        expect(self.el("[data-preview-version]")).to_have_count(0)


if __name__ == "__main__":
    unittest.main()

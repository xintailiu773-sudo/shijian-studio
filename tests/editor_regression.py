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
            "/collaboration.js": ("collaboration.js", "application/javascript"),
            "/author-style.js": ("author-style.js", "application/javascript"),
            "/assets/writing-desk.webp": ("assets/writing-desk.webp", "image/webp"),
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
        expect(self.el("#autosaveStatus")).to_contain_text("已自动保存")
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
        # The draft already committed before ownership changed. A stale editor
        # may not create or replace an editing draft for the moved article.
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.page.reload()
        expect(self.el("#storageStatus")).to_have_text("本地数据库已就绪")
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

    def test_v6_backup_roundtrip_preserves_adoptions_pending_basis_and_deleted_sources(self):
        self.start()
        data = self.backup_fixture()
        data["version"] = 6
        idea = next(row for row in data["records"] if row["type"] == "idea")
        topic = next(row for row in data["records"] if row["type"] == "topic")
        article = next(row for row in data["records"] if row["type"] == "article")
        stamp = "2026-11-30T03:00:00Z"
        basis = {"title": "策划时的旧标题", "angle": "选定切入点", "hook": ""}
        selection = {"selectedDirection": "人工核对的方向", "notes": "虚构交接要点", "discussionId": "discussion-1"}
        live_source = {"ideaId": idea["id"], "discussionId": "discussion-1", "title": idea["title"],
                       "body": idea.get("body", ""), "direction": selection["selectedDirection"], "notes": selection["notes"]}
        historic_source = {**live_source, "ideaId": "deleted-idea", "discussionId": "deleted-discussion",
                           "body": "已删除灵感的虚构原文"}
        idea.update(creativeSelection=selection, creativeDiscussions=[{"id": "discussion-1", "text": "虚构讨论", "savedAt": stamp}])
        topic.update(creativeSource=live_source, planningTopic={**basis, "title": "等待回填的依据"},
                     confirmedBriefId="brief-1", planningBriefs=[{"id": "brief-1", "text": "采用的策划正文",
                                                                "savedAt": stamp, "topicSnapshot": basis}])
        article.update(sourceSnapshot={"topicId": topic["id"], "topic": basis, "briefId": "brief-1",
                                       "briefText": "采用的策划正文", "creativeSource": live_source})
        data["drafts"].append({"key": "new:qa:article", "type": "article", "accountId": "qa",
                               "fields": {"title": "带已删来源的虚构草稿", "body": "仍在写作"},
                               "sourceSnapshot": {"topicId": "deleted-topic", "topic": basis,
                                                  "briefId": "deleted-brief", "briefText": "仍可读取的策划原文",
                                                  "creativeSource": historic_source}})
        self.select_backup(data)
        self.confirm_backup()
        self.assertEqual(self.page.evaluate("db.version"), 6)
        before = self.snapshot()
        self.nav("library")
        with self.page.expect_download() as download:
            self.el("#exportData").click()
        exported = json.loads(Path(download.value.path()).read_text())
        self.assertEqual(exported["version"], 6)
        self.assertEqual({name: exported[name] for name in before}, before)

        isolated = self.browser.new_context()
        self.addCleanup(isolated.close)
        restored = isolated.new_page()
        restored.goto(self.url)
        expect(restored.locator("#storageStatus")).to_have_text("本地数据库已就绪")
        # The receiving default account has a different timestamp. Leave it intact.
        exported["accounts"] = [row for row in exported["accounts"] if row["id"] != "default"]
        restored.locator('[data-page="library"]').click()
        restored.locator("#importFile").set_input_files({
            "name": "workflow-v6.json", "mimeType": "application/json", "buffer": json.dumps(exported).encode(),
        })
        restored.locator("#backupConfirm").click()
        expect(restored.locator("#backupSummary")).to_contain_text("导入完成")
        self.assertEqual(restored.evaluate("all()"), before["records"])
        self.assertEqual(restored.evaluate("allDrafts()"), before["drafts"])
        restored.locator("#accountSelect").select_option("qa")
        restored.locator('[data-page="articles"]').click()
        restored.locator("#quickAdd").click()
        restored.locator("#articleSource summary").click()
        expect(restored.locator("#articleSource")).to_contain_text("来源选题（来源已删除）")
        expect(restored.locator("#articleSource")).to_contain_text("已删除灵感的虚构原文")
        expect(restored.locator("#articleSource")).to_contain_text("仍可读取的策划原文")
        restored.locator("#cancelEdit").click()
        expect(restored.locator("#modal")).to_be_hidden()
        restored.evaluate("""async () => {
            await navigator.serviceWorker.ready;
            if (!navigator.serviceWorker.controller) {
              await new Promise(resolve => navigator.serviceWorker.addEventListener('controllerchange', resolve, {once: true}));
            }
        }""")
        isolated.set_offline(True)
        restored.reload()
        expect(restored.locator("#storageStatus")).to_have_text("本地数据库已就绪")
        restored.locator('[data-page="articles"]').click()
        restored.locator("#quickAdd").click()
        restored.locator("#articleSource summary").click()
        expect(restored.locator("#articleSource")).to_contain_text("仍可读取的策划原文")

        self.select_backup({**data, "version": 7})
        expect(self.el("#backupReasons")).to_contain_text("当前应用最高支持 v6")
        expect(self.el("#backupConfirm")).to_be_disabled()
        self.assertEqual(self.snapshot(), before)

    def test_v6_backup_rejects_wrong_discussion_and_missing_adopted_brief(self):
        self.start()
        baseline = self.snapshot()
        for expected in ("采用的方向或讨论来源无效", "当前采用的策划版本不存在"):
            data = self.backup_fixture()
            data["version"] = 6
            if expected.startswith("采用"):
                target = next(row for row in data["records"] if row["type"] == "idea")
                target["creativeSelection"] = {"selectedDirection": "手工方向", "notes": "", "discussionId": "missing"}
            else:
                target = next(row for row in data["records"] if row["type"] == "topic")
                target["confirmedBriefId"] = "missing"
            self.select_backup(data)
            expect(self.el("#backupReasons")).to_contain_text(expected)
            expect(self.el("#backupConfirm")).to_be_disabled()
            self.assertEqual(self.snapshot(), baseline)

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
        cases = ["{", [], {**data, "version": 7}, {**data, "version": 1}, {**data, "unknown": []}, {**data, "versions": {}},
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

    def seed_trash(self):
        self.start()
        data = self.backup_fixture()
        data["records"][2]["publishDate"] = self.page.evaluate("dateKey(new Date())")
        data["records"].append({
            "id": "other", "accountId": "qa", "type": "article", "title": "另一篇虚构文章",
        })
        for table in ("versions", "events"):
            data[table].append({**data[table][0], "id": "other-"+table, "articleId": "other"})
        data["drafts"].append({**data["drafts"][0], "key": "edit:article"})
        self.select_backup(data)
        self.confirm_backup()
        self.el("#accountSelect").select_option("qa")
        self.nav("articles")
        expect(self.el("#articleList [data-edit='article']")).to_be_visible()

    def trash_article(self):
        self.nav("articles")
        self.el("#articleList [data-edit='article']").click()
        expect(self.el("#modal")).to_be_visible()
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el("#deleteItem").click()
        expect(self.el("#modal")).to_be_hidden()
        self.nav("trash")
        expect(self.el("[data-trash-restore='article']")).to_be_visible()

    def purge_article(self, accept=True):
        decisions = iter([True, accept])
        def handle(dialog):
            if next(decisions):
                dialog.accept()
            else:
                dialog.dismiss()
        self.page.on("dialog", handle)
        try:
            self.el("[data-trash-purge='article']").click()
        finally:
            self.page.remove_listener("dialog", handle)

    def test_trash_preserves_all_data_and_restore_reopens_draft(self):
        self.seed_trash()
        before = self.snapshot()
        expect(self.el("#calendarGrid [data-edit='article']")).to_have_count(1)
        self.trash_article()
        deleted = self.snapshot()
        article = next(row for row in deleted["records"] if row["id"] == "article")
        self.assertTrue(article.pop("deletedAt"))
        self.assertEqual(deleted, before)
        expect(self.el("#articleList [data-edit='article']")).to_have_count(0)
        expect(self.el("#recentArticles [data-edit='article']")).to_have_count(0)
        expect(self.el("#calendarGrid [data-edit='article']")).to_have_count(0)
        expect(self.el("#draftCount")).to_have_text("1")
        expect(self.el("#trashList")).to_contain_text("虚构账号")
        expect(self.el("#trashList")).to_contain_text("删除于")
        self.el("#trashList summary").click()
        expect(self.el("#trashList")).to_contain_text("虚构正文")
        self.nav("articles")
        self.el("#articleSearch").fill("虚构文章")
        expect(self.el("#articleList [data-edit='article']")).to_have_count(0)
        self.nav("trash")
        self.el("#accountSelect").select_option("default")
        expect(self.el("[data-trash-restore]")).to_have_count(0)
        self.el("#accountSelect").select_option("qa")
        self.el("[data-trash-restore='article']").click()
        expect(self.el("#articleList [data-edit='article']")).to_have_count(1)
        self.assertEqual(self.snapshot(), before)
        self.nav("articles")
        self.el("#articleList [data-edit='article']").click()
        expect(self.field("body")).to_have_value("虚构草稿")
        expect(self.field("topicId")).to_have_value("topic")
        expect(self.el("[data-preview-version]")).to_have_count(1)
        expect(self.el("#articleTimeline")).to_contain_text("虚构创建")

    def test_purge_cancel_rollback_and_precise_cleanup(self):
        self.seed_trash()
        self.trash_article()
        self.page.evaluate("""() => writeStores(['drafts','versions','events'],tx=>{
          tx.objectStore('drafts').add({key:'edit:default:article',accountId:'default',type:'article'});
          for(const name of ['versions','events'])
            tx.objectStore(name).add({id:'foreign-'+name,accountId:'default',articleId:'article'});
        })""")
        before = self.snapshot()
        self.purge_article(accept=False)
        self.assertEqual(self.snapshot(), before)
        self.page.evaluate("""() => {
          const originalDelete=IDBObjectStore.prototype.delete;
          IDBObjectStore.prototype.delete=function(...args){
            const request=originalDelete.apply(this,args);
            if(this.name==='events'&&window.abortPurge)request.onsuccess=()=>this.transaction.abort();
            return request;
          };
          window.abortPurge=true;
        }""")
        self.purge_article()
        expect(self.el("#toast")).to_contain_text("操作未完成")
        self.assertEqual(self.snapshot(), before)
        self.page.evaluate("window.abortPurge=false")
        self.purge_article()
        expect(self.el("#toast")).to_contain_text("已永久删除")
        expected = copy.deepcopy(before)
        expected["records"] = [row for row in expected["records"] if row["id"] != "article"]
        next(row for row in expected["records"] if row["id"] == "topic").pop("articleId")
        expected["drafts"] = [row for row in expected["drafts"] if row["accountId"] != "qa"]
        for table in ("versions", "events"):
            expected[table] = [row for row in expected[table]
                               if (row["accountId"], row["articleId"]) != ("qa", "article")]
        self.assertEqual(self.snapshot(), expected)
        # Remove deliberately injected foreign invalid fixtures before validating the export.
        self.page.evaluate("""() => writeStores(['drafts','versions','events'],tx=>{
          tx.objectStore('drafts').delete('edit:default:article');
          for(const name of ['versions','events'])tx.objectStore(name).delete('foreign-'+name);
        })""")
        self.nav("library")
        with self.page.expect_download() as export:
            self.el("#exportData").click()
        self.select_backup(json.loads(Path(export.value.path()).read_text()))
        expect(self.el("#backupSummary")).to_contain_text("冲突 0 · 无效 0")

    def test_restore_leaves_topic_link_to_other_article_intact(self):
        self.seed_trash()
        self.trash_article()
        self.page.evaluate("""() => writeStores(['records'],tx=>{
          const store=tx.objectStore('records');
          const request=store.get('topic');
          request.onsuccess=()=>store.put({...request.result,articleId:'other'});
        })""")
        before = self.snapshot()
        self.el("[data-trash-restore='article']").click()
        expect(self.el("#toast")).to_contain_text("关联需要核对")
        next(row for row in before["records"] if row["id"] == "article").pop("deletedAt")
        self.assertEqual(self.snapshot(), before)

    def test_trash_backup_roundtrip_and_stale_tab_cannot_purge_restored_article(self):
        self.seed_trash()
        self.trash_article()
        self.nav("library")
        with self.page.expect_download() as export:
            self.el("#exportData").click()
        data = json.loads(Path(export.value.path()).read_text())
        # Match the default account under the existing strict backup conflict policy.
        isolated = self.browser.new_context()
        self.addCleanup(isolated.close)
        other = isolated.new_page()
        other.goto(self.url)
        expect(other.locator("#storageStatus")).to_have_text("本地数据库已就绪")
        data["accounts"] = [r for r in data["accounts"] if r["id"] != "default"]
        other.locator('[data-page="library"]').click()
        other.locator("#importFile").set_input_files({
            "name": "trash.json", "mimeType": "application/json", "buffer": json.dumps(data).encode(),
        })
        other.locator("#backupConfirm").click()
        expect(other.locator("#backupSummary")).to_contain_text("导入完成")
        other.locator("#accountSelect").select_option("qa")
        other.locator('[data-page="trash"]').click()
        expect(other.locator("[data-trash-restore='article']")).to_be_visible()
        actual = other.evaluate("""async () => {
          const archived=await readStore(STORE,s=>s.get('article'));
          return [archived.deletedAt,(await articleHistory(VERSIONS,'article','qa')).length,
                  (await articleHistory(EVENTS,'article','qa')).length,
                  (await getDraft('edit:qa:article','qa')).fields.body];
        }""")
        self.assertEqual(actual, [next(r for r in data["records"] if r["id"] == "article")["deletedAt"],
                                  1, 1, "虚构草稿"])

        self.nav("trash")
        expect(self.el("[data-trash-purge='article']")).to_be_visible()
        peer = self.context.new_page()
        peer.goto(self.url)
        peer.locator('[data-page="trash"]').click()
        peer.locator("[data-trash-restore='article']").click()
        expect(peer.locator("#toast")).to_contain_text("已恢复")
        snapshot = self.snapshot()
        # Invoke the stale tab action in place so focusing it does not refresh the list first.
        self.page.on("dialog", lambda dialog: dialog.accept())
        self.page.evaluate("""() => {
          const article = records.find(row=>row.id==='article');
          if(isTrashed(article))return changeTrash(article,true);
        }""")
        expect(self.el("#toast")).to_contain_text("操作未完成")
        self.assertEqual(self.snapshot(), snapshot)

    def collaboration_editor(self, page, record_id=None):
        self.nav(page)
        selector = f"[data-edit='{record_id}']" if record_id else "[data-edit]"
        list_id = {"ideas": "ideaList", "topics": "topicList", "articles": "articleList"}[page]
        self.el(f"#{list_id} {selector}").click()
        self.el("#collaborationPanel > summary").click()

    def collaboration_save(self, text):
        self.el("#aiResult").fill(text)
        self.el("#aiSave").click()
        expect(self.el("#aiStatus")).to_contain_text("已新增一条")

    def test_idea_handoff_prompt_history_and_planning(self):
        self.start()
        self.context.grant_permissions(["clipboard-read", "clipboard-write"])
        private = "虚构正文：老电梯等人。"
        title = "虚构电梯"
        self.nav("ideas")
        self.el("#quickAdd").click()
        self.field("title").fill(title)
        self.field("body").fill(private)
        self.el("#saveAndContinue").click()
        expect(self.el("#collaborationPanel")).to_have_attribute("open", "")
        self.el("#aiGenerate").click()
        expect(self.el("#aiPrompt")).to_be_visible()
        prompt = self.el("#aiPrompt").input_value()
        for text in (private, title, "保留它的真实意思", "最多给出 3 个真正不同的方向",
                     "不足 3 个不凑数", "只推荐最值得发展的一个", "独特观察", "已知事实、推断和待核实内容",
                     "等作者选择", "不在结尾添加探索问题清单"):
            self.assertIn(text, prompt)
        self.assertNotRegex(prompt, r"5[–～-]7|推荐 2[–～-]3")
        expect(self.el("#aiPrompt")).to_have_attribute("readonly", "")
        self.el('[data-share="idea"]').uncheck()
        self.assertNotIn(private, self.el("#aiPrompt").input_value())
        self.el("#aiCopy").click()
        expect(self.el("#aiStatus")).to_have_text("已复制提示词。")
        self.assertEqual(self.page.evaluate("navigator.clipboard.readText()"), self.el("#aiPrompt").input_value())

        first = "虚构讨论：只写动作与顺序。"
        self.collaboration_save(first)
        self.el("#aiHistory summary").click()
        self.el("[data-ai-edit]").click()
        expect(self.el("#aiResult")).to_have_value(first)
        second = "虚构讨论修订：先比较两次按键。"
        self.collaboration_save(second)
        self.el("#aiDiscussion").select_option("0")
        initial_direction = "虚构方向：观察按钮前的协作"
        self.el("#aiDirection").fill(initial_direction)
        self.el("#aiSaveDirection").click()
        expect(self.el("#aiStatus")).to_have_text("已保存选定方向。")
        self.close_draft()
        self.page.reload()
        self.collaboration_editor("ideas")
        expect(self.el("#aiHistory details")).to_have_count(2)
        expect(self.el("#aiDirection")).to_have_value(initial_direction)
        idea = next(row for row in self.snapshot()["records"] if row["type"] == "idea")
        self.assertEqual(idea["body"], private)
        self.assertEqual([entry["text"] for entry in idea["creativeDiscussions"]], [first, second])
        self.assertTrue(all(entry["savedAt"] for entry in idea["creativeDiscussions"]))
        expect(self.el("#aiHistory summary").first).to_contain_text("最近保存")

        expect(self.el("#aiDiscussion")).to_have_value("0")
        expect(self.el("#aiDiscussionText")).to_have_value(first)
        self.el("#aiDiscussionText").evaluate("(input) => input.select()")
        self.el("#aiUseExcerpt").click()
        expect(self.el("#aiNotes")).to_have_value(first)
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el("#aiDiscussion").select_option("1")
        expect(self.el("#aiDirection")).to_have_value(initial_direction)
        expect(self.el("#aiNotes")).to_have_value("")
        self.el("#aiDiscussion").select_option("0")
        self.el("#aiDiscussionText").evaluate("(input) => input.select()")
        self.el("#aiUseExcerpt").click()
        self.el("#aiFocus").click()
        self.assertIn("只深入作者选定的这一个方向", self.el("#aiPrompt").input_value())
        self.assertNotIn(second, self.el("#aiPrompt").input_value())
        direction = "虚构方向：一次没有说出口的协作"
        self.el("#aiDirection").fill(direction)
        self.el("#aiSaveDirection").click()
        expect(self.el("#aiStatus")).to_have_text("已保存选定方向。")
        self.el("#aiCreateTopic").click()
        expect(self.field("title")).to_have_value(direction)
        expect(self.field("angle")).to_have_value(direction)
        expect(self.el('#linkedIdeas input').first).to_be_checked()
        self.el("#formFields summary").filter(has_text="创作来源").click()
        expect(self.el("#formFields")).to_contain_text(first)
        self.close_draft()
        self.nav("ideas")
        self.el("#ideaList [data-create-topic-from-idea]").click()
        expect(self.field("title")).to_have_value(direction)
        self.field("angle").fill("虚构选题描述：观察谁先伸手")
        self.save()
        self.collaboration_editor("topics")
        self.el("#aiGenerate").click()
        expect(self.el("#aiPrompt")).to_be_visible()
        prompt = self.el("#aiPrompt").input_value()
        for text in (private, title, direction, first, "虚构选题描述", "A. 选题名称", "B. 文章核心问题",
                     "3–5 个有效部分", "最多 3 个标题方向", "最多 2 种开头构思",
                     "不复述上游灵感和发散材料", "标记支撑不足的观点", "K. 待核实资料",
                     "L. 写作注意事项"):
            self.assertIn(text, prompt)
        self.assertNotIn(second, prompt)
        for key in ("idea", "direction", "creative", "topic"):
            self.el(f'[data-share="{key}"]').uncheck()
        without_sources = self.el("#aiPrompt").input_value()
        self.el("#aiCopy").click()
        self.assertEqual(self.page.evaluate("navigator.clipboard.readText()"), without_sources)
        for text in (private, title, direction, first, "虚构选题描述"):
            self.assertNotIn(text, without_sources)
        self.collaboration_save("虚构策划：从动作写起")
        self.el("#aiHistory summary").click()
        self.el("[data-ai-edit]").click()
        self.collaboration_save("虚构策划修订：对照两个早晨")
        self.el("#aiHistory summary").nth(1).click()
        self.el('[data-ai-adopt="1"]').click()
        expect(self.el("#aiStatus")).to_have_text("已采用此版内容策划。")
        self.close_draft()
        self.page.reload()
        self.collaboration_editor("topics")
        expect(self.el("#aiHistory details")).to_have_count(2)
        expect(self.el("#aiHistory summary").first).to_contain_text("最近保存")
        topic = next(row for row in self.snapshot()["records"] if row["type"] == "topic")
        self.assertEqual(topic["linkedIdeaIds"], [idea["id"]])
        selected_idea = next(row for row in self.snapshot()["records"] if row["type"] == "idea")
        discussion_id = selected_idea["creativeDiscussions"][0]["id"]
        self.assertEqual(selected_idea["creativeSelection"],
                         {"selectedDirection": direction, "discussionId": discussion_id, "notes": first})
        self.assertEqual(topic["creativeSource"],
                         {"ideaId": idea["id"], "discussionId": discussion_id, "title": title,
                          "body": private, "direction": direction, "notes": first})
        self.assertEqual(topic["angle"], "虚构选题描述：观察谁先伸手")
        self.assertEqual([entry["text"] for entry in topic["planningBriefs"]],
                         ["虚构策划：从动作写起", "虚构策划修订：对照两个早晨"])
        self.assertEqual(topic["confirmedBriefId"], topic["planningBriefs"][0]["id"])
        self.assertNotIn("planningTopic", topic)
        self.assertEqual(topic["planningBriefs"][0]["topicSnapshot"]["angle"], "虚构选题描述：观察谁先伸手")
        expect(self.el("#aiHistory summary").nth(1)).to_contain_text("当前采用")

    def test_focus_reply_is_adopted_atomically_and_handed_off_with_original_source(self):
        self.start()
        self.create_record("ideas", {"title": "虚构的等候", "body": "门合上前有人叫住我。"})
        idea_id = self.snapshot()["records"][0]["id"]
        self.collaboration_editor("ideas", idea_id)
        self.collaboration_save("虚构发散：从第二次停顿写等待。")
        self.collaboration_save("另一轮虚构发散：比较不同门铃声。")
        before = self.snapshot()
        first = before["records"][0]["creativeDiscussions"][0]

        self.el("#aiDiscussion").select_option("0")
        direction = "等待时的第二次停顿"
        self.el("#aiDirection").fill(direction)
        self.el("#aiNotes").fill("这一轮先观察响声和动作。")
        self.el("#aiFocus").click()
        expect(self.el("#aiSave")).to_have_text("保存并采用本次成果")
        prompt = self.el("#aiPrompt").input_value()
        for text in ("一次只交付一张", "500 字以内", "选题交接卡", "三步推进思路",
                     "需要作者补充或核实的材料", "主要表达风险", "不要重新发散、连续追问或代写文章"):
            self.assertIn(text, prompt)
        self.assertNotIn("最多给出 3 个真正不同的方向", prompt)
        self.assertNotIn("比较不同门铃声", prompt)

        reply = "\n核心问题：第二次停顿何时发生？\n三步：写响声；写停步；回看两人的动作。\n"
        self.el("#aiResult").fill(reply)
        self.page.evaluate("""() => {
            window.failFocusSave = true;
            const put = IDBObjectStore.prototype.put;
            IDBObjectStore.prototype.put = function(row) {
                const write = put.call(this, row);
                if (window.failFocusSave && this.name === 'records' && row.creativeSelection) {
                    write.addEventListener('success', () => this.transaction.abort(), {once: true});
                }
                return write;
            };
        }""")
        self.el("#aiSave").click()
        expect(self.el("#aiStatus")).to_contain_text("全部输入仍在")
        expect(self.el("#aiResult")).to_have_value(reply)
        expect(self.el("#aiNotes")).to_have_value("这一轮先观察响声和动作。")
        expect(self.el("#aiDirection")).to_have_value(direction)
        expect(self.el("#aiDiscussion")).to_have_value("0")
        expect(self.el("#aiSave")).to_have_text("保存并采用本次成果")
        self.assertEqual(self.snapshot(), before)

        self.page.evaluate("window.failFocusSave = false")
        self.el("#aiSave").click()
        expect(self.el("#aiStatus")).to_contain_text("已保存并采用本次成果")
        expect(self.el("#aiNotes")).to_have_value(reply)
        expect(self.el("#aiResult")).to_have_value("")
        expect(self.el("#aiSave")).to_have_text("保存为新记录")
        selected = self.snapshot()["records"][0]
        selection = {"selectedDirection": direction, "discussionId": first["id"], "notes": reply}
        self.assertEqual(selected["creativeSelection"], selection)
        self.assertEqual(selected["creativeDiscussions"][:2], before["records"][0]["creativeDiscussions"])
        self.assertEqual(len(selected["creativeDiscussions"]), 3)
        self.assertEqual(selected["creativeDiscussions"][-1]["text"], reply)
        self.assertNotEqual(selected["creativeDiscussions"][-1]["id"], first["id"])

        self.el("#aiCreateTopic").click()
        expect(self.field("title")).to_have_value(direction)
        draft = self.snapshot()["drafts"][0]
        self.assertEqual(draft["creativeSource"]["discussionId"], first["id"])
        self.assertEqual(draft["creativeSource"]["notes"], reply)
        self.close_draft()
        self.page.reload()
        self.collaboration_editor("ideas", idea_id)
        expect(self.el("#aiNotes")).to_have_value(reply)
        expect(self.el("#aiDirection")).to_have_value(direction)
        expect(self.el("#aiDiscussion")).to_have_value("0")
        self.collaboration_save("保存普通虚构讨论，继续保留当前采用项。")
        self.assertEqual(self.snapshot()["records"][0]["creativeSelection"], selection)

    def test_focus_adoption_supports_manual_direction_and_legacy_discussion(self):
        self.start()
        for linked in (False, True):
            with self.subTest(linked=linked):
                idea_id = "legacy-linked" if linked else "legacy-manual"
                legacy = {
                    "id": idea_id, "accountId": "default", "type": "idea",
                    "title": "虚构旧灵感", "selectedDirection": "由作者给出的方向",
                    "creativeDiscussions": [{"text": "既有虚构回复", "savedAt": "2026-01-01T00:00:00Z"}],
                }
                self.page.evaluate("row => writeStores([STORE], tx => tx.objectStore(STORE).add(row))", legacy)
                self.page.reload()
                self.collaboration_editor("ideas", idea_id)
                expect(self.el("#aiDirection")).to_have_value(legacy["selectedDirection"])
                if linked:
                    self.el("#aiDiscussion").select_option("0")
                self.el("#aiFocus").click()
                self.el("#aiResult").fill("虚构交接卡：从同一次停顿开场。")
                self.el("#aiSave").click()
                expect(self.el("#aiStatus")).to_contain_text("已保存并采用本次成果")
                idea = next(row for row in self.snapshot()["records"] if row["id"] == idea_id)
                self.assertEqual(idea["creativeSelection"]["selectedDirection"], legacy["selectedDirection"])
                self.assertEqual(idea["creativeSelection"]["notes"], "虚构交接卡：从同一次停顿开场。")
                self.assertEqual(idea["creativeDiscussions"][0]["text"], legacy["creativeDiscussions"][0]["text"])
                self.assertEqual(len(idea["creativeDiscussions"]), 2)
                if linked:
                    self.assertEqual(idea["creativeSelection"]["discussionId"], idea["creativeDiscussions"][0]["id"])
                    self.assertNotEqual(idea["creativeSelection"]["discussionId"], idea["creativeDiscussions"][1]["id"])
                else:
                    self.assertNotIn("discussionId", idea["creativeSelection"])
                    self.assertNotIn("id", idea["creativeDiscussions"][0])
                self.close_draft()

    def test_manual_direction_resumes_handoff_without_replacing_another_draft(self):
        self.start()
        self.create_record("ideas", {"title": "虚构灵感甲", "body": "旧窗台"})
        self.create_record("ideas", {"title": "虚构灵感乙", "body": "楼梯转角"})
        ideas = {row["title"]: row["id"] for row in self.snapshot()["records"]}
        self.collaboration_editor("ideas", ideas["虚构灵感甲"])
        self.el("#aiDirection").fill("手工选择的方向")
        self.el("#aiNotes").fill("只观察动作")
        self.el("#aiCreateTopic").click()
        expect(self.field("title")).to_have_value("手工选择的方向")
        self.field("title").fill("保留这份选题草稿")
        self.close_draft()

        self.nav("ideas")
        self.el(f'#ideaList [data-create-topic-from-idea="{ideas["虚构灵感乙"]}"]').first.click()
        expect(self.el("#toast")).to_contain_text("已有未完成的选题草稿")
        self.el(f'#ideaList [data-create-topic-from-idea="{ideas["虚构灵感甲"]}"]').first.click()
        expect(self.field("title")).to_have_value("保留这份选题草稿")
        saved = self.snapshot()
        self.assertEqual(saved["drafts"][0]["creativeSource"]["notes"], "只观察动作")
        self.assertNotIn("discussionId", saved["drafts"][0]["creativeSource"])

    def test_planning_basis_is_persisted_per_account_and_topic(self):
        self.start()
        self.nav("topics")
        self.el("#quickAdd").click()
        self.field("title").fill("甲选题的原始依据")
        self.field("angle").fill("第一次确认的切入点")
        self.el("#saveAndContinue").click()
        expect(self.el("#aiPlanningBasis")).to_contain_text("甲选题的原始依据")
        first = self.snapshot()["records"][0]["id"]
        self.field("title").fill("尚未用于策划的新标题")
        self.save()

        self.create_record("topics", {"title": "乙选题的依据"})
        second = next(row["id"] for row in self.snapshot()["records"] if row["title"] == "乙选题的依据")
        self.collaboration_editor("topics", second)
        self.el("#aiGenerate").click()
        expect(self.el("#aiPlanningBasis")).to_contain_text("乙选题的依据")
        self.close_draft()
        self.create_account("隔离用虚构账号")
        self.create_record("topics", {"title": "隔离账号的选题"})
        self.collaboration_editor("topics")
        expect(self.el("#aiPlanningBasis")).not_to_contain_text("甲选题")
        self.el("#aiGenerate").click()
        expect(self.el("#aiPlanningBasis")).to_contain_text("隔离账号的选题")
        self.close_draft()
        self.el("#accountSelect").select_option("default")
        self.page.reload()

        self.collaboration_editor("topics", first)
        expect(self.field("title")).to_have_value("尚未用于策划的新标题")
        expect(self.el("#aiPlanningBasis")).to_contain_text("甲选题的原始依据")
        self.el("#aiGenerate").click()
        expect(self.el("#aiPrompt")).to_be_visible()
        self.assertIn("第一次确认的切入点", self.el("#aiPrompt").input_value())
        self.el("#aiResult").fill("普通文本策划")
        self.page.evaluate("""() => {
            window.rejectPlanningSave = true;
            const put = IDBObjectStore.prototype.put;
            IDBObjectStore.prototype.put = function(row) {
                const write = put.call(this, row);
                if (window.rejectPlanningSave && this.name === 'records' && row.id === editingId) {
                    write.addEventListener('success', () => this.transaction.abort(), {once: true});
                }
                return write;
            };
        }""")
        self.el("#aiSave").click()
        expect(self.el("#aiStatus")).to_contain_text("保存失败")
        expect(self.el("#aiResult")).to_have_value("普通文本策划")
        failed = next(row for row in self.snapshot()["records"] if row["id"] == first)
        self.assertEqual(failed["planningTopic"]["title"], "甲选题的原始依据")
        self.assertNotIn("planningBriefs", failed)
        self.page.evaluate("window.rejectPlanningSave = false")
        self.collaboration_save("普通文本策划")
        rows = {row["title"]: row for row in self.snapshot()["records"]}
        saved = rows["尚未用于策划的新标题"]
        self.assertNotIn("planningTopic", saved)
        self.assertEqual(saved["planningBriefs"][0]["topicSnapshot"]["title"], "甲选题的原始依据")
        self.assertEqual(rows["乙选题的依据"]["planningTopic"]["title"], "乙选题的依据")
        self.assertEqual(rows["隔离账号的选题"]["planningTopic"]["title"], "隔离账号的选题")

    def test_article_keeps_adopted_brief_when_upstream_changes_or_is_deleted(self):
        self.start()
        self.create_record("ideas", {"title": "虚构原始灵感", "body": "虚构灵感原文"})
        idea = self.snapshot()["records"][0]["id"]
        self.collaboration_editor("ideas", idea)
        self.collaboration_save("虚构的发散回复")
        self.el("#aiDiscussion").select_option("0")
        self.el("#aiDirection").fill("已经选择的方向")
        self.el("#aiNotes").fill("已经采用的要点")
        self.el("#aiCreateTopic").click()
        expect(self.field("title")).to_have_value("已经选择的方向")
        self.save()
        self.create_record("topics", {"title": "另一个选题"})
        topics = {row["title"]: row["id"] for row in self.snapshot()["records"] if row["type"] == "topic"}
        topic = topics["已经选择的方向"]
        other_topic = topics["另一个选题"]
        self.collaboration_editor("topics", topic)
        self.collaboration_save("应该进入文章的策划原文")
        self.collaboration_save("更新但尚未采用的策划")
        self.el("#aiHistory summary").nth(1).click()
        self.el('[data-ai-adopt="1"]').click()
        expect(self.el("#aiStatus")).to_contain_text("已采用")
        self.close_draft()

        self.el(f'#topicList [data-create-article-from-topic="{topic}"]').click()
        expect(self.field("body")).to_have_value("")
        self.el("#articleSource summary").click()
        expect(self.el("#articleSource")).to_contain_text("应该进入文章的策划原文")
        expect(self.el("#articleSource")).not_to_contain_text("更新但尚未采用")
        self.field("body").fill("作者已写的段落")
        self.close_draft()
        handoff = self.snapshot()["drafts"][0]["sourceSnapshot"]
        self.assertEqual(handoff["creativeSource"]["ideaId"], idea)
        self.assertEqual(handoff["creativeSource"]["body"], "虚构灵感原文")
        self.assertIn("discussionId", handoff["creativeSource"])

        self.nav("topics")
        self.el(f'#topicList [data-create-article-from-topic="{other_topic}"]').click()
        expect(self.el("#toast")).to_contain_text("已有未完成的新文章草稿")
        self.collaboration_editor("topics", topic)
        self.el("#aiHistory summary").first.click()
        self.el('[data-ai-adopt="0"]').click()
        expect(self.el("#aiStatus")).to_contain_text("已采用")
        self.field("title").fill("之后修改的选题")
        self.save()

        self.nav("ideas")
        self.el(f'#ideaList [data-edit="{idea}"]').click()
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el("#deleteItem").click()
        expect(self.el("#modal")).to_be_hidden()
        draft = self.snapshot()["drafts"][0]
        self.assertEqual(draft["fields"]["linkedIdeaIds"], [])
        self.assertEqual(draft["sourceSnapshot"], handoff)

        self.page.reload()
        self.nav("topics")
        self.el(f'#topicList [data-create-article-from-topic="{topic}"]').click()
        expect(self.field("body")).to_have_value("作者已写的段落")
        self.el("#articleSource summary").click()
        expect(self.el("#articleSource")).to_contain_text("原始灵感（来源已删除）")
        expect(self.el("#articleSource")).to_contain_text("应该进入文章的策划原文")
        self.save()
        self.nav("topics")
        self.el(f'#topicList [data-create-article-from-topic="{topic}"]').click()
        expect(self.field("body")).to_have_value("作者已写的段落")
        self.close_draft()

        self.nav("topics")
        self.el(f'#topicList [data-edit="{topic}"]').click()
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el("#deleteItem").click()
        expect(self.el("#modal")).to_be_hidden()
        article = next(row for row in self.snapshot()["records"] if row["type"] == "article")
        self.assertNotIn("topicId", article)
        self.assertEqual(article["sourceSnapshot"], handoff)
        self.nav("articles")
        self.el("#articleList [data-edit]").click()
        self.el("#articleSource summary").click()
        expect(self.el("#articleSource")).to_contain_text("来源选题（来源已删除）")
        expect(self.el("#articleSource")).to_contain_text("虚构灵感原文")

    def test_article_handoff_recovers_after_another_tab_saves_the_draft(self):
        self.start()
        self.create_record("topics", {"title": "用于并发的选题"})
        self.el("#topicList [data-create-article-from-topic]").click()
        expect(self.field("title")).to_have_value("用于并发的选题")
        peer = self.context.new_page()
        self.addCleanup(peer.close)
        peer.goto(self.url)
        expect(peer.locator("#storageStatus")).to_have_text("本地数据库已就绪")
        peer.locator('[data-page="topics"]').click()
        peer.locator("#topicList [data-create-article-from-topic]").click()
        expect(peer.locator('#editForm [name="title"]')).to_have_value("用于并发的选题")
        peer.locator('#editForm [name="body"]').fill("另一标签页写入的正文")
        peer.locator('#editForm [type="submit"]').click()
        expect(peer.locator("#modal")).to_be_hidden()
        self.field("body").fill("本页过时输入")
        expect(self.el("#autosaveStatus")).to_contain_text("自动保存失败")
        self.assertEqual(self.snapshot()["drafts"], [])
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el('#editForm [type="submit"]').click()
        expect(self.field("body")).to_have_value("另一标签页写入的正文")
        self.assertEqual(sum(row["type"] == "article" for row in self.snapshot()["records"]), 1)

    def test_paragraph_feedback_keeps_body_draft_and_history(self):
        self.page.set_viewport_size({"width": 390, "height": 780})
        self.start()
        self.article_with_history()
        original = self.snapshot()
        self.field("body").fill("虚构正文的未提交修订")
        expect(self.el("#autosaveStatus")).to_contain_text("已自动保存")
        self.el("#collaborationPanel > summary").click()
        excerpts = ["虚构原句一。", "虚构原句二。"]
        for excerpt in excerpts:
            self.el("#aiExcerpt").fill(excerpt)
            self.el("#aiQuestion").fill("虚构问题：转折是否清楚？")
            self.el("#aiGenerate").click()
            prompt = self.el("#aiPrompt").input_value()
            for text in (excerpt, "虚构问题", "可选的最小改法", "不重写全文"):
                self.assertIn(text, prompt)
            self.assertNotIn("未提交修订", prompt)
            self.el('[data-share="excerpt"]').uncheck()
            self.assertNotIn(excerpt, self.el("#aiPrompt").input_value())
            self.el('[data-share="excerpt"]').check()
            self.collaboration_save("虚构反馈：补动作。")
        expect(self.field("body")).to_have_value("虚构正文的未提交修订")
        result = self.snapshot()
        self.assertEqual(result["records"][0]["body"], original["records"][0]["body"])
        self.assertEqual(result["versions"], original["versions"])
        self.assertEqual(result["events"], original["events"])
        self.assertEqual(result["drafts"][0]["fields"]["body"], "虚构正文的未提交修订")
        self.assertEqual([entry["excerpt"] for entry in result["records"][0]["paragraphFeedback"]], excerpts)

        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el("#deleteItem").click()
        expect(self.el("#modal")).to_be_hidden()
        self.nav("trash")
        self.el("[data-trash-restore]").click()
        expect(self.el("#toast")).to_contain_text("文章已恢复")
        self.collaboration_editor("articles")
        expect(self.el("#aiHistory details")).to_have_count(2)
        expect(self.field("body")).to_have_value("虚构正文的未提交修订")
        expect(self.el("[data-preview-version]")).to_have_count(1)
        self.assertEqual(self.snapshot(), result)

    def test_collaboration_account_isolation_and_backup_restore(self):
        self.start()
        account_a = self.create_account("虚构协作账号甲")
        data = self.backup_fixture()
        for table in ("records", "drafts", "versions", "events"):
            for row in data[table]:
                row["accountId"] = account_a
        data["drafts"][0]["key"] = f"edit:{account_a}:article"
        # Keep the populated account already on disk. Use the real existing metadata.
        data["accounts"] = [row for row in self.snapshot()["accounts"] if row["id"] == account_a]
        saved_at = "2025-01-01T12:00:00.000Z"
        data["records"][0].update(selectedDirection="甲的虚构方向",
                                  creativeDiscussions=[{"text": "甲的虚构讨论", "savedAt": saved_at}])
        data["records"][1].update(inspirationDirection="甲的虚构方向",
                                  planningBriefs=[{"text": "甲的虚构策划", "savedAt": saved_at}])
        data["records"][2]["paragraphFeedback"] = [
            {"text": "甲的虚构反馈", "excerpt": "虚构片段", "question": "虚构问题", "savedAt": saved_at}
        ]
        self.select_backup(data)
        self.confirm_backup()
        self.collaboration_editor("ideas", "idea")
        expect(self.el("#aiDirection")).to_have_value("甲的虚构方向")
        self.close_draft()
        self.create_account("虚构协作账号乙")
        self.create_record("ideas", {"title": "乙的灵感", "body": "乙的虚构正文"})
        self.collaboration_editor("ideas")
        expect(self.el("#aiHistory details")).to_have_count(0)
        expect(self.el("#aiDirection")).to_have_value("")
        self.el("#aiGenerate").click()
        self.assertNotIn("甲的", self.el("#aiPrompt").input_value())
        self.assertIn("乙的虚构正文", self.el("#aiPrompt").input_value())
        self.close_draft()
        self.el("#accountSelect").select_option(account_a)
        self.collaboration_editor("ideas", "idea")
        expect(self.el("#aiDirection")).to_have_value("甲的虚构方向")
        self.close_draft()
        self.nav("library")
        with self.page.expect_download() as download:
            self.el("#exportData").click()
        exported = json.loads(Path(download.value.path()).read_text())
        expected = self.snapshot()
        self.assertEqual(exported["records"], expected["records"])
        self.assertEqual(expected["drafts"], exported["drafts"])
        for table in ("events", "versions"):
            self.assertEqual(expected[table], exported[table])

        # Re-import into a fresh profile whose default account metadata matches.
        isolated = self.browser.new_context()
        self.addCleanup(isolated.close)
        other = isolated.new_page()
        other.goto(self.url)
        expect(other.locator("#storageStatus")).to_have_text("本地数据库已就绪")
        default = next(row for row in exported["accounts"] if row["id"] == "default")
        other.evaluate("row => putAccount(row)", default)
        other.locator('[data-page="library"]').click()
        other.locator("#importFile").set_input_files({
            "name": "collaboration.json", "mimeType": "application/json",
            "buffer": json.dumps(exported).encode(),
        })
        other.locator("#backupConfirm").click()
        expect(other.locator("#backupSummary")).to_contain_text("导入完成")
        other.locator("#accountSelect").select_option(account_a)
        other.locator('[data-page="topics"]').click()
        other.locator("#topicList [data-edit='topic']").click()
        other.locator("#collaborationPanel > summary").click()
        other.locator("#aiGenerate").click()
        expect(other.locator("#aiPrompt")).to_be_visible()
        prompt = other.locator("#aiPrompt").input_value()
        self.assertIn("甲的虚构方向", prompt)
        self.assertIn("虚构灵感", prompt)
        other.locator("#aiHistory summary").click()
        expect(other.locator("#aiHistory details")).to_contain_text("甲的虚构策划")
        pending = {"title": "虚构选题", "angle": "", "hook": ""}
        self.assertEqual(other.evaluate("all()"), [
            {**row, "planningTopic": pending} if row["id"] == "topic" else row
            for row in expected["records"]
        ])
        self.assertEqual(other.evaluate("allDrafts()"), expected["drafts"])

        invalid = copy.deepcopy(data)
        invalid["records"][2]["paragraphFeedback"][0].pop("excerpt")
        self.select_backup(invalid)
        expect(self.el("#backupReasons")).to_contain_text("段落反馈建议格式无效")
        expect(self.el("#backupConfirm")).to_be_disabled()
        conflict = copy.deepcopy(data)
        conflict["records"][1]["planningBriefs"][0]["text"] = "不同的虚构策划"
        self.select_backup(conflict)
        expect(self.el("#backupSummary")).to_contain_text("冲突 1")
        expect(self.el("#backupConfirm")).to_be_disabled()
        self.assertEqual(self.snapshot(), expected)

    def style_versions(self, account="default"):
        row = next(item for item in self.snapshot()["accounts"] if item["id"] == account)
        return row.get("authorStyleVersions", [])

    def test_author_style_empty_edit_analysis_and_restore(self):
        self.start()
        self.create_record("articles", {"title": "虚构旧巷", "body": "巷口下雨。\n有人收起一把伞。"})
        self.create_record("articles", {"title": "虚构河岸", "body": "河水只响了一声。\n脚步沿着石板走远。"})
        originals = self.snapshot()["records"]
        self.nav("author-style")
        self.assertEqual(self.style_versions(), [])
        expect(self.el('[data-style-field="traits"]')).to_have_value("")
        self.el('[data-style-field="traits"]').fill("原档案：先写动作")
        self.el("#styleSave").click()
        expect(self.el("#styleStatus")).to_have_text("新档案版本已保存。")
        original_version = self.style_versions()[0]
        ids = {item["title"]: item["id"] for item in originals}
        self.el("#styleArticle").select_option(ids["虚构旧巷"])
        self.el("#styleLikes").fill("满意：原样留下当事人的动作")
        self.el("#styleDislikes").fill("不满意：结尾太直白")
        self.el("#styleAddSample").click()
        expect(self.el("#styleStatus")).to_contain_text("样本已保存")
        self.el("#styleArticle").select_option(ids["虚构河岸"])
        self.el("#styleScope").select_option("excerpt")
        self.el("#styleExcerpt").fill("脚步沿着石板走远。")
        self.el("#styleAddSample").click()
        expect(self.el('#styleSamples [data-style-share="sample"]')).to_have_count(2)

        self.el("#styleGenerate").click()
        expect(self.el("#styleStatus")).to_contain_text("先勾选")
        expect(self.el("#stylePromptBox")).to_be_hidden()
        for checkbox in self.el('#styleSamples [data-style-share="sample"]').all():
            checkbox.check()
        self.el("#styleGenerate").click()
        prompt = self.el("#stylePrompt").input_value()
        for text in ("巷口下雨。", "脚步沿着石板走远。", "结尾太直白", "跨作品", "单篇", "分析说明"):
            self.assertIn(text, prompt)
        self.assertNotIn("河水只响了一声。", prompt)
        self.assertNotIn("原档案：先写动作", prompt)
        self.el("#styleShareCurrent").check()
        expect(self.el("#stylePromptBox")).to_be_hidden()
        self.el("#styleGenerate").click()
        self.assertIn("原档案：先写动作", self.el("#stylePrompt").input_value())
        self.context.grant_permissions(["clipboard-read", "clipboard-write"])
        self.el("#styleCopy").click()
        self.assertEqual(self.page.evaluate("navigator.clipboard.readText()"),
                         self.el("#stylePrompt").input_value())

        proposal = {"fields": {**original_version["fields"], "traits": "新建议：保留短句"},
                    "analysisNote": "虚构证据只用于此次验收"}
        self.el("#styleAnalysisInput").fill("不是 JSON")
        self.el("#styleLoadAnalysis").click()
        expect(self.el("#styleStatus")).to_contain_text("无法读取")
        self.assertEqual(len(self.style_versions()), 1)
        self.el("#styleAnalysisInput").fill(" ```json\n" + json.dumps(proposal) + "\n```")
        self.el("#styleLoadAnalysis").click()
        expect(self.el('[data-style-field="traits"]')).to_have_value("新建议：保留短句")
        self.assertEqual(len(self.style_versions()), 1)
        self.el('[data-style-field="rhythm"]').fill("作者确认：段间留白")
        self.el("#styleSave").click()
        expect(self.el("#styleStatus")).to_have_text("新档案版本已保存。")
        expect(self.el("#styleVersions option")).to_have_count(3)
        self.assertEqual(self.style_versions()[-1]["analysisNote"], proposal["analysisNote"])
        self.assertEqual(self.style_versions()[-1]["fields"]["rhythm"], "作者确认：段间留白")

        self.el("#styleVersions").select_option(original_version["id"])
        expect(self.el("#styleVersionPreview")).to_be_visible()
        self.assertIn("原档案：先写动作", self.el("#styleVersionPreview").input_value())
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el("#styleRestore").click()
        expect(self.el("#styleStatus")).to_contain_text("旧档案已恢复")
        self.assertEqual(len(self.style_versions()), 3)
        self.assertEqual(self.style_versions()[-1]["fields"], original_version["fields"])
        # Remove the whole-article snapshot and retain the other source.
        sample = next(row for row in self.snapshot()["records"] if row["id"] == ids["虚构旧巷"])["styleSamples"][0]
        self.page.once("dialog", lambda dialog: dialog.accept())
        self.el(f'[data-style-remove="{sample["id"]}"]').click()
        expect(self.el("#styleStatus")).to_have_text("样本已移除。")
        current = self.snapshot()["records"]
        self.assertEqual({row["id"]: row["body"] for row in current}, {row["id"]: row["body"] for row in originals})
        self.assertEqual(sum(len(row["styleSamples"]) for row in current), 1)
        self.page.reload()
        self.nav("author-style")
        expect(self.el('[data-style-field="traits"]')).to_have_value("原档案：先写动作")
        expect(self.el('#styleSamples [data-style-share="sample"]')).to_have_count(1)

    def test_author_style_pending_feedback_and_opt_in_all_flows(self):
        self.start()
        self.create_record("ideas", {"title": "虚构灵感", "body": "窗外灯亮了。"})
        self.create_record("topics", {"title": "虚构主题", "angle": "灯与窗"})
        self.create_record("articles", {"title": "虚构成稿", "body": "灯照到半扇窗。"})
        article = next(row for row in self.snapshot()["records"] if row["type"] == "article")
        self.nav("author-style")
        self.el('[data-style-field="preserve"]').fill("私有档案：保留短停顿")
        self.el("#styleSave").click()
        expect(self.el("#styleStatus")).to_have_text("新档案版本已保存。")
        self.el("#styleFeedbackArticle").select_option(article["id"])
        self.el("#styleAccepted").fill("采纳：删去解释")
        self.el("#styleRejected").fill("拒绝：加一句格言")
        self.el("#styleChanges").fill("最终把结尾停在窗框上")
        self.el("#styleKeep").fill("留下不完整的光线")
        self.el("#styleAddFeedback").click()
        expect(self.el("#stylePending")).to_contain_text("待确认")
        self.assertEqual(len(self.style_versions()), 1)
        self.assertEqual(self.style_versions()[-1]["decisions"], [])
        self.el('#stylePending [data-style-share="feedback"]').check()
        self.el("#styleSave").click()
        expect(self.el("#stylePending")).to_contain_text("已确认")
        self.assertEqual(len(self.style_versions()), 2)
        latest = self.style_versions()[-1]
        self.assertEqual(latest["decisions"][0]["rejected"], "拒绝：加一句格言")
        current_article = next(row for row in self.snapshot()["records"] if row["id"] == article["id"])
        self.assertEqual(current_article["styleFeedback"][0]["confirmedAt"], latest["savedAt"])
        self.assertEqual(current_article["body"], article["body"])

        for page, rule in (("ideas", "不要因档案而排除"), ("topics", "读者需要优先"), ("articles", "避免统一成模板腔")):
            self.collaboration_editor(page)
            if page == "articles":
                self.el("#aiExcerpt").fill("灯照到半扇窗。")
                self.el("#aiQuestion").fill("保留停顿吗？")
            share = self.el('[data-share="style"]')
            expect(share).not_to_be_checked()
            self.el("#aiGenerate").click()
            expect(self.el("#aiPrompt")).to_be_visible()
            content = self.el("#aiPrompt").input_value()
            self.assertNotIn("私有档案", content)
            self.assertNotIn("加一句格言", content)
            share.check()
            content = self.el("#aiPrompt").input_value()
            for text in ("私有档案", "拒绝：加一句格言", rule):
                self.assertIn(text, content)
            share.uncheck()
            self.assertNotIn("私有档案", self.el("#aiPrompt").input_value())
            self.close_draft()

    def test_author_style_account_and_backup_roundtrip(self):
        self.start()
        account_a = self.create_account("虚构作者甲")
        self.create_record("ideas", {"title": "甲的虚构灵感", "body": "甲看到河边的芦苇。"})
        self.create_record("articles", {"title": "甲的虚构作品", "body": "芦苇离水很近。"})
        article = next(row for row in self.snapshot()["records"] if row["type"] == "article")
        self.nav("author-style")
        self.el('[data-style-field="traits"]').fill("甲专有档案")
        self.el("#styleSave").click()
        expect(self.el("#styleStatus")).to_contain_text("新档案版本")
        self.el("#styleArticle").select_option(article["id"])
        self.el("#styleAddSample").click()
        expect(self.el("#styleStatus")).to_contain_text("样本已保存")
        self.el("#styleFeedbackArticle").select_option(article["id"])
        self.el("#styleKeep").fill("甲待确认的表达观察")
        self.el("#styleAddFeedback").click()
        expect(self.el("#stylePending")).to_contain_text("待确认")
        self.el('#styleSamples [data-style-share="sample"]').check()
        self.el("#styleGenerate").click()
        self.assertIn("芦苇", self.el("#stylePrompt").input_value())
        self.create_account("虚构作者乙")
        self.create_record("ideas", {"title": "乙的虚构灵感", "body": "乙看到窗边的叶子。"})
        self.nav("author-style")
        expect(self.el('[data-style-field="traits"]')).to_have_value("")
        expect(self.el("#styleSamples")).to_contain_text("暂无样本")
        expect(self.el("#stylePrompt")).to_have_value("")
        expect(self.el("#styleArticle option")).to_have_count(1)
        self.collaboration_editor("ideas")
        expect(self.el('[data-share="style"]')).to_be_disabled()
        self.el("#aiGenerate").click()
        self.assertNotIn("甲", self.el("#aiPrompt").input_value())
        self.close_draft()
        self.nav("library")
        with self.page.expect_download() as download:
            self.el("#exportData").click()
        data = json.loads(Path(download.value.path()).read_text())
        source = next(row for row in data["accounts"] if row["id"] == account_a)
        self.assertEqual(source["authorStyleVersions"][0]["fields"]["traits"], "甲专有档案")
        self.assertIn("styleSamples", next(row for row in data["records"] if row["id"] == article["id"]))

        target_context = self.browser.new_context()
        self.addCleanup(target_context.close)
        target = target_context.new_page()
        target.goto(self.url)
        expect(target.locator("#storageStatus")).to_have_text("本地数据库已就绪")
        # Avoid the existing strict same-key check on a newly-created default account.
        data["accounts"] = [row for row in data["accounts"] if row["id"] != "default"]
        target.locator('[data-page="library"]').click()
        target.locator("#importFile").set_input_files({
            "name": "style-backup.json", "mimeType": "application/json", "buffer": json.dumps(data).encode()
        })
        target.locator("#backupConfirm").click()
        expect(target.locator("#backupSummary")).to_contain_text("导入完成")
        target.locator("#accountSelect").select_option(account_a)
        target.locator('[data-page="author-style"]').click()
        expect(target.locator('[data-style-field="traits"]')).to_have_value("甲专有档案")
        expect(target.locator("#styleSamples")).to_contain_text("甲的虚构作品")
        expect(target.locator("#stylePending")).to_contain_text("待确认")
        self.assertEqual(source["authorStyleVersions"][-1]["decisions"], [])
        self.assertEqual(target.evaluate("all()"), data["records"])
        restored = target.evaluate("allAccounts()")
        self.assertEqual(next(row for row in restored if row["id"] == account_a), source)

        invalid = copy.deepcopy(data)
        next(row for row in invalid["records"] if row["type"] == "idea")["styleSamples"] = []
        self.select_backup(invalid)
        expect(self.el("#backupReasons")).to_contain_text("风格资料 styleSamples 格式无效")
        expect(self.el("#backupConfirm")).to_be_disabled()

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

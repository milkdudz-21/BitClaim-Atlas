from overlay import OverlayMode, ICON, app_identity
from storage import personal_stock, combine
from focus import yield_route, lookup, explore, tasks, describe as item_details
from planner import linked_plan,link_goals,calculate,building,api,sync
import sys,json,os,subprocess,time,shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, Future
from threading import Thread
from datetime import datetime
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,
    QLabel,QPushButton,QLineEdit,QComboBox,QListWidget,QTableWidget,QTableWidgetItem,
    QHeaderView,QSpinBox,QCheckBox,QProgressBar,QAbstractItemView,QFrame)
from PySide6.QtCore import Qt,QTimer,QVariantAnimation,QEasingCurve
from PySide6.QtGui import QColor,QIcon

ROOT=Path(os.getenv('LOCALAPPDATA',Path.home()))/'BitClaimAtlas'
CSS="""
QWidget {background:#101922;color:#e8f0f4;font: 10pt "Segoe UI";}
QFrame#card {background:#18252f;border:1px solid #2a3b47;border-radius:12px;}
QLabel,QCheckBox {background:transparent;}
QCheckBox::indicator {width:12px;height:12px;border:1px solid #638391;border-radius:3px;background:#12202b;}
QCheckBox::indicator:checked {background:#70dfbd;border:2px solid #395f60;width:10px;height:10px;}
QLabel#brand {font:700 17pt "Segoe UI";color:#72e2c2}
QLabel#title {font:600 19pt "Segoe UI";}
QLabel#section {font:600 12pt "Segoe UI";}
QLabel#muted {color:#a0b6c5;}
QLabel#accent {color:#72e2c2;font-weight:600;}
QPushButton,QLineEdit,QComboBox,QSpinBox {border:1px solid #364957;background:#203341;border-radius:6px;padding:7px;}
QPushButton:hover {background:#304858;}
QPushButton#go {color:#102028;background:#70dfbd;font-weight:600;}
QPushButton#go:hover {background:#98f2d6;}
QPushButton:disabled {color:#788c99;background:#23323c;}
QListWidget,QTableWidget {background:#14212b;border:none;outline:0;alternate-background-color:#192833;selection-background-color:#23544f;}
QListWidget::item {padding:8px;}
QHeaderView::section {background:#233542;color:#c2d2db;border:none;text-align:left;padding:8px;}
QProgressBar {background:#2a404d;border:none;border-radius:4px;max-height:8px;}
QProgressBar::chunk {background:#6ce1bc;border-radius:4px;}
"""

def label(text,style='muted'):
    w=QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(style)
    return w

def button(text,fn,primary=False):
    b=QPushButton(text)
    b.clicked.connect(fn)
    if primary: b.setObjectName('go')
    return b

def row(layout,*widgets):
    h=QHBoxLayout()
    for w in widgets:
        if w is None: h.addStretch()
        else: h.addWidget(w)
    layout.addLayout(h)

def card(layout,stretch):
    frame=QFrame()
    frame.setObjectName('card')
    layout.addWidget(frame,stretch)
    box=QVBoxLayout(frame)
    box.setContentsMargins(18,18,18,18)
    box.setSpacing(8)
    return box


def stock_snapshot(cid,pid):
    claim=api('claims/'+cid+'/inventories')
    if not isinstance(claim.get('buildings'),list):
        raise ValueError('Incomplete claim snapshot')
    sources,failed=personal_stock(pid) if pid else ({},[])
    if failed:
        raise ValueError('Unavailable: '+', '.join(failed))
    return claim,sources


def fetch_stock(future,cid,pid):
    try:future.set_result(stock_snapshot(cid,pid))
    except Exception as exc:future.set_exception(exc)


class Window(OverlayMode,QMainWindow):
    def __init__(self, demo=False):
        super().__init__()
        self.demo=demo
        self.setWindowTitle('BitClaim Atlas')
        self.resize(1190,795)
        self.setMinimumSize(1080,690)
        self.pool=ThreadPoolExecutor(1)
        self.data=None
        self.keys=[]
        self.goals=[]
        self.recipes={}
        self.state={}
        self.file=ROOT/'plans.json'
        self.map_process=None
        self.target_file=Path(os.environ['LOCALAPPDATA'])/'BitClaimAtlasMap'/f'target-{os.getpid()}.json'
        legacy=ROOT.parent/'BitClaimSync'
        if not demo and not ROOT.exists() and (legacy/'plans.json').exists():
            try:
                ROOT.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(legacy/'plans.json',self.file)
                if (legacy/'recipes').exists():
                    shutil.copytree(legacy/'recipes',ROOT/'recipes')
            except OSError:
                pass
        if not demo and self.file.exists():
            try: self.state=json.loads(self.file.read_text())
            except (ValueError,OSError): pass
        self.main=QWidget()
        self.setCentralWidget(self.main)
        v=QVBoxLayout(self.main)
        v.setContentsMargins(24,18,24,14)
        v.setSpacing(9)
        outer=v
        header=QWidget()
        outer.addWidget(header)
        v=QVBoxLayout(header)
        v.setContentsMargins(0,0,0,0)
        v.setSpacing(9)
        self.search=QLineEdit()
        self.search.setPlaceholderText('Claim name or plan URL')
        self.search.setMaximumWidth(210)
        self.search.returnPressed.connect(self.find)
        self.results=QComboBox()
        self.results.setFixedWidth(235)
        self.results.activated.connect(self.select)
        self.results.addItem('Choose a claim')
        emblem=QLabel()
        emblem.setPixmap(QIcon(str(ICON)).pixmap(36,36))
        row(v,emblem,label('BitClaim Atlas','brand'),button('Overlay  F8',self.toggle_overlay),None,self.search,button('Search',self.find),
            self.results,button('Sync now',self.reload,True))
        self.title=label('Find your settlement','title')
        self.meta=label('Search by claim name, then choose your region.')
        self.stamp=label('','accent')
        row(v,self.title,self.meta,None,self.stamp)
        self.profile=self.state.get('profile')
        self.sources={}
        self.failed=[]
        self.raw=None
        self.player=QLineEdit()
        self.player.setPlaceholderText('Player name')
        self.player.setMaximumWidth(175)
        self.player.returnPressed.connect(self.focus_player)
        self.mode=QComboBox()
        self.mode.addItems(['Claim plan','My tasks','Gather','Craft','Skill levels','Inventory'])
        self.mode.currentTextChanged.connect(self.render)
        self.mode.setEnabled(True)
        self.badge=label('Choose a player to filter tasks','accent')
        self.note=''
        row(v,label('Focus player','section'),self.player,button('Load skills',self.focus_player),
            self.badge,None,button('Scan ingredients',self.scan),self.mode)
        self.filters=[]
        for text in ['Bags','Cache','Vehicles','House','Claim']:
            cb=QCheckBox(text)
            if text=='Vehicles':cb.setToolTip('Count items and cargo in your boats, carts and wagons')
            cb.setChecked(True)
            cb.toggled.connect(self.recount)
            self.filters.append(cb)
        self.filtertext=QLineEdit()
        self.filtertext.setPlaceholderText('Filter inventory…')
        self.filtertext.setMaximumWidth(190)
        self.filtertext.textChanged.connect(self.render)
        self.filtertext.hide()
        self.source_note=label('')
        row(v,label('Count stock from'),*self.filters,self.source_note,None,self.filtertext)
        v=outer
        body=QHBoxLayout()
        body.setSpacing(15)
        v.addLayout(body,1)
        l=card(body,3)
        r=card(body,7)
        l.addWidget(label('Upgrade goals','section'))
        self.tech=QComboBox()
        self.tech.setMinimumContentsLength(18)
        self.tech.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        l.addWidget(self.tech)
        l.addWidget(button('＋  Add research',self.addtech))
        self.build=QComboBox()
        self.build.setEditable(True)
        self.build.setInsertPolicy(QComboBox.NoInsert)
        self.build.setMinimumContentsLength(18)
        self.build.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.build.lineEdit().setPlaceholderText('Find building…')
        self.build.completer().setFilterMode(Qt.MatchContains)
        self.build.completer().setCaseSensitivity(Qt.CaseInsensitive)
        self.qty=QSpinBox()
        self.qty.setRange(1,999)
        self.qty.setPrefix('× ')
        self.loadbutton=button('Load building catalog',self.catalogue)
        l.addWidget(self.loadbutton)
        row(l,self.build,self.qty)
        l.addWidget(button('＋  Add building',self.addbuilding))
        self.list=QListWidget()
        l.addWidget(self.list,1)
        l.addWidget(button('Remove selected goal',self.remove))
        l.addWidget(button('Open plan in BitCraft Sync ↗',self.open_reference))
        self.steps=label('')
        self.steps.setWordWrap(True)
        self.steps.setMaximumHeight(95)
        l.addWidget(self.steps)
        self.summary=label('Materials','section')
        self.missing=QCheckBox('Shortages only')
        self.missing.toggled.connect(self.render)
        self.copy_button=button('Copy list',self.copy,True)
        row(r,self.summary,None,self.missing,self.copy_button)
        self.timeline=QWidget()
        tools=QHBoxLayout(self.timeline)
        tools.setContentsMargins(0,0,0,0)
        self.phase=QComboBox()
        self.phase.setMinimumWidth(185)
        self.profession=QComboBox()
        self.profession.addItem('All professions')
        self.profession.currentTextChanged.connect(self.render)
        self.profession.setMinimumWidth(145)
        self.yields=QComboBox()
        self.yields.addItems(['Reference yields','Weighted yields'])
        self.yields.setToolTip('Fish oil estimates: reference plan or weighted Bitjita output')
        self.yields.setCurrentIndex(self.state.get('yield_mode',0))
        self.yields.currentIndexChanged.connect(self.render)
        self.phase.activated.connect(self.render)
        self.mine=QCheckBox('My skills only')
        self.mine.toggled.connect(self.render)
        tools.addWidget(self.phase)
        tools.addWidget(self.profession)
        tools.addWidget(self.mine)
        tools.addStretch()
        tools.addWidget(self.yields)
        self.timeline.hide()
        r.addWidget(self.timeline)
        self.bar=QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setValue(0)
        r.addWidget(self.bar)
        self.table=QTableWidget(0,5)
        self.table.setHorizontalHeaderLabels(['Material','Need','In stock','Short','Action'])
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        for i,width in enumerate((79,90,78,104),1):self.table.setColumnWidth(i,width)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.currentCellChanged.connect(self.describe)
        self.table.cellClicked.connect(self.open_node)
        r.addWidget(self.table,1)
        self.detail=label('Select a material to locate stock or plan a craft.')
        self.detail.setWordWrap(True)
        self.detail.setFixedHeight(60)
        r.addWidget(self.detail)
        self.craft=button('Break into ingredients',self.expand)
        self.legend=label('Stock excludes locked slots')
        footer=QWidget()
        r.addWidget(footer)
        bottom=QVBoxLayout(footer)
        bottom.setContentsMargins(0,0,0,0)
        row(bottom,self.craft,button('Reset recipes',self.reset),None,self.legend)
        self.status=label('Read-only   /   Bitjita public data   •   Plans stay on this PC')
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.setup_overlay(v,l.parentWidget(),r,header,footer)
        self.planner_header=header
        self.drawer=QFrame()
        self.drawer.setObjectName('card')
        drawer_layout=QVBoxLayout(self.drawer)
        drawer_layout.setContentsMargins(8,4,8,8)
        self.node_label=label('','accent')
        self.marker_file=self.target_file.with_suffix('.markers')
        self.marker_timer=QTimer(self)
        self.marker_timer.timeout.connect(self.read_markers)
        self.site_picker=QComboBox()
        self.site_picker.setMinimumContentsLength(14)
        self.site_picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.site_picker.setToolTip('Choose another gathering node for this material')
        self.site_picker.activated.connect(self.change_site)
        row(drawer_layout,self.node_label,self.site_picker,None,button('Hide map  ↑',self.hide_map))
        self.map_host=QWidget()
        self.map_host.setAttribute(Qt.WA_NativeWindow)
        self.map_host.setStyleSheet('background:#0b141e')
        drawer_layout.addWidget(self.map_host,1)
        self.drawer.hide()
        self.drawer.setFixedHeight(0)
        v.insertWidget(0,self.drawer)
        self.slide=QVariantAnimation(self)
        self.slide.setDuration(260)
        self.slide.setEasingCurve(QEasingCurve.OutCubic)
        self.slide.valueChanged.connect(self.slide_frame)
        self.slide.finished.connect(self.slide_done)
        self.map_open=False
        self.start_compact='--overlay' in sys.argv and not demo
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.stock_job=None
        self.stock_epoch=0
        self.auto_timer=QTimer(self)
        self.auto_timer.setInterval(30000)
        self.auto_timer.timeout.connect(self.auto_stock)
        self.stock_poll=QTimer(self)
        self.stock_poll.timeout.connect(self.finish_stock)
        if not demo:self.auto_timer.start()
        if self.profile:
            self.player.setText(self.profile['name'])
            self.badge.setText(self.profile['name']+'  ·  Saved skills')
            self.mode.setCurrentText(self.state.get('mode','My tasks'))
        if self.state.get('last'):
            self.run(lambda:self.refresh_data(self.state['last']),self.refreshed,'Refreshing saved claim…')

    def auto_stock(self):
        if not self.raw or self.timer.isActive() or self.stock_job is not None:return
        self.stock_epoch_at_start=self.stock_epoch
        self.stock_job=Future()
        pid=(self.profile or {}).get('pid','')
        Thread(target=fetch_stock,args=(self.stock_job,self.cid,pid),daemon=True).start()
        self.stock_poll.start(150)

    def stock_status(self,text,tip):
        self.stamp.setText(text)
        self.stamp.setToolTip(tip)
        self.hint.setToolTip(tip)
        if self.compact:self.hint.setText('Pinned  ·  '+text)

    def row_identity(self,i):
        cell=self.table.item(i,0) if i>=0 else None
        if not cell:return None
        target=cell.data(Qt.UserRole)
        return target[0] if target else cell.text().split('  ',1)[-1]

    def finish_stock(self):
        if not self.stock_job.done():return
        if QApplication.activePopupWidget() or QApplication.mouseButtons()!=Qt.NoButton:return
        job,self.stock_job=self.stock_job,None
        self.stock_poll.stop()
        if self.stock_epoch_at_start!=self.stock_epoch or self.timer.isActive():return
        old=self.raw,self.sources,self.failed
        try:
            inv,sources=job.result()
            if not inv['buildings'] and self.raw[2].get('buildings'):
                raise ValueError('Empty claim response')
            if inv!=self.raw[2] or sources!=self.sources or self.failed:
                selected=self.row_identity(self.table.currentRow())
                scroll=self.table.verticalScrollBar().value()
                current=self.table.currentItem()
                visible=current and self.table.viewport().rect().contains(self.table.visualItemRect(current).center())
                goal=self.list.currentRow()
                detail=self.detail.text()
                self.raw=(self.raw[0],self.raw[1],inv)
                self.sources,self.failed=sources,[]
                self.recount()
                if goal>=0:self.list.setCurrentRow(goal)
                if selected:
                    for i in range(self.table.rowCount()):
                        if self.row_identity(i)==selected:
                            self.table.setCurrentCell(i,0)
                            break
                self.table.verticalScrollBar().setValue(scroll)
                if visible and self.table.currentItem():self.table.scrollToItem(self.table.currentItem())
                if self.map_open:self.detail.setText(detail)
            self.stock_status(datetime.now().strftime('Auto 30s · %H:%M:%S'),
                              'Stock checked every 30 seconds. F5 also refreshes skills and research.')
        except Exception as exc:
            changed=self.raw is not old[0]
            self.raw,self.sources,self.failed=old
            if changed:self.recount()
            self.stock_status('Stock stale · retrying','Keeping previous counts. '+str(exc)[:100])

    def run(self,fn,done,msg):
        if self.timer.isActive():return
        self.stock_epoch+=1
        self.main.setEnabled(False)
        self.status.setText(msg)
        if self.compact:self.hint.setText('Syncing…')
        self.done=done
        self.task=self.pool.submit(fn)
        self.timer.start(80)

    def poll(self):
        if not self.task.done():
            if self.note:self.status.setText(self.note)
            return
        self.note=''
        self.timer.stop()
        self.main.setEnabled(True)
        self.status.setText('Bitjita   /   Public inventory snapshot   •   Check access and reserves before spending.')
        try:self.done(self.task.result())
        except Exception as e:
            self.status.setText('Update stopped • '+str(e)[:145]+'   Try again or choose another goal.')
            if self.compact:self.hint.setText('Sync failed · F5 to retry')

    def find(self):
        q=self.search.text().strip()
        if '://' in q:
            def load():
                cid,needs=linked_plan(q)
                result=self.refresh_data(cid)
                return cid,result,link_goals(result[0][1],needs)
            def imported(payload):
                cid,result,goals=payload
                saved=self.state.setdefault(cid,dict(goals=[],recipes={}))
                for g in goals:
                    if g not in saved['goals']:saved['goals'].append(g)
                self.search.clear()
                self.refreshed(result)
                if self.profile:self.scan()
            self.run(load,imported,'Reading linked goals and claim inventory…')
        elif q:self.run(lambda:api('claims',q=q,limit=100)['claims'],self.found,'Finding claims…')

    def found(self,claims):
        self.results.clear()
        self.results.addItem('Choose a claim')
        for c in claims:self.results.addItem(f"{c['name']} · {c['regionName']} ({c['regionId']})",str(c['entityId']))
        if len(claims)==1:
            self.results.setCurrentIndex(1)
            self.select()
        elif claims:self.results.showPopup()
        else:self.status.setText('No claims found. Try a shorter name.')

    def select(self):
        cid=self.results.currentData()
        if cid:self.run(lambda:self.refresh_data(cid),self.refreshed,'Reading research and storage…')

    def reload(self):
        if self.data or self.state.get('last'):
            cid=self.cid if self.data else self.state['last']
            self.run(lambda:self.refresh_data(cid),self.refreshed,'Refreshing claim and player skills…')
        else:self.find()

    def refresh_data(self,cid):
        data=sync(cid)
        if self.profile:
            try:
                profile=lookup(self.profile['name'])
                return data,profile,personal_stock(profile['pid'])
            except Exception:return data,None,({},['Bags','Cache','Vehicles','House'])
        return data,None,({},[])

    def refreshed(self,result):
        data,profile,(self.sources,self.failed)=result
        if profile:
            self.profile=profile
            self.badge.setText(profile['name']+'  ·  Skills synced')
        elif self.profile:
            self.badge.setText(self.profile['name']+'  ·  Saved skills')
        self.loaded(data)

    def focus_player(self):
        name=self.player.text().strip()
        if not self.data or not name:
            self.status.setText('Select a claim and enter a player name first.')
            return
        def get():
            p=lookup(name)
            return p,personal_stock(p['pid'])
        def done(result):
            p,(self.sources,self.failed)=result
            self.profile=p
            self.recount()
            self.badge.setText(p['name']+'  ·  Skills synced')
            self.mode.setEnabled(True)
            self.mode.setCurrentText('My tasks')
            self.render()
            self.scan()
        self.run(get,done,'Finding player skills…')

    def scan(self):
        if not self.data or not self.profile:
            self.status.setText('Select a claim and load player skills first.')
            return
        def done(result):
            self.mode.setCurrentText('My tasks')
            self.render()
            self.status.setText('Skill check complete. Verify tools, access, inputs and station unlocks in game.')
        self.run(lambda:explore(self.data,self.goals,self.recipes,ROOT,True,
                     lambda msg:setattr(self,'note',msg)),done,'Scanning recipe requirements…')

    def recount(self,render=True):
        if not self.raw:return
        active={cb.text() for cb in self.filters if cb.isChecked()}
        c,t,inv=self.raw
        selected={k:v for k,v in self.sources.items() if k in active}
        self.data,self.labels,self.counts=combine((c,t,inv if 'Claim' in active else {'buildings':[]}),
                                                selected,(self.profile or {}).get('pid',''))
        message='   •   '.join(f"{cb.text()} {sum(1 for v in self.counts.values() if v[cb.text()])} types"
                                 for cb in self.filters if cb.text() in active)
        if self.failed:message='Unavailable: '+', '.join(self.failed)+' · Excluded from totals'
        elif not self.profile:message='Load a player for personal stock'
        self.source_note.setText(message)
        if render is not None:self.render()

    def loaded(self,data):
        self.raw=data
        self.recount(None)
        c,ts,inv=data
        self.cid=str(c['entityId'])
        self.title.setText(c['name'])
        self.meta.setText(f"   {c['regionName']} · Region {c['regionId']}    /    Tier {c['tier']} {str(c.get('path') or '').title()}    /    Storage sites: {len(inv['buildings'])}")
        self.results.clear()
        self.results.addItem(c['name']+' · '+c['regionName'],self.cid)
        self.stock_status('Sample plan' if self.demo else datetime.now().strftime('Auto 30s · %H:%M:%S'),
                          'Stock checked every 30 seconds. F5 also refreshes skills and research.')
        if not self.demo:self.auto_timer.start()
        self.tech.clear()
        choices=[t for t in ts if not t['isResearched'] and not t['cannotBeResearched'] and t['status'] in ('available','locked')]
        choices.sort(key=lambda t:(t['status']!='available',t['techType']!='settlement',t['tier']))
        for t in choices:self.tech.addItem(t['name']+' · '+t['status'],t)
        old=self.state.get(self.cid)
        done={str(t['id']) for t in ts if t['isResearched']}
        self.goals=[g for g in old['goals'] if g.get('tid') not in done] if old else []
        self.recipes=old['recipes'] if old else {}
        if not old and choices and choices[0]['status']=='available':self.addtech()
        else:self.render()
        if self.start_compact:
            self.start_compact=False
            self.toggle_overlay()
        if not inv['buildings']:self.status.setText('No claim inventory returned. Claim storage counts as zero.')

    def addtech(self):
        t=self.tech.currentData()
        if t and not any(g.get('tid')==str(t['id']) for g in self.goals):
            self.goals.append(dict(tid=str(t['id']),name=t['name']))
            self.render()

    def catalogue(self):
        def fill(items):
            self.build.clear()
            for x in items:
                if x['showInCompendium']:self.build.addItem(x['name'],x['id'])
            self.build.setCurrentIndex(-1)
            self.loadbutton.hide()
        self.run(lambda:api('buildings'),fill,'Loading construction catalog…')

    def addbuilding(self):
        i=self.build.findText(self.build.currentText())
        if i<0 or not self.data:
            self.status.setText('Connect a claim and choose a building from the catalog first.')
            return
        bid=self.build.itemData(i)
        def add(g):
            self.goals.append(dict(g,qty=self.qty.value()))
            self.render()
        self.run(lambda:building(bid),add,'Checking construction costs…')

    def remove(self):
        i=self.list.currentRow()
        if i>=0:
            self.goals.pop(i)
            self.render()

    def reset(self):
        self.recipes={}
        self.render()

    def expand(self):
        if self.mode.currentText()!='Claim plan':return
        k=self.current()
        if not k:return
        if k in self.recipes:
            self.recipes.pop(k)
            self.render()
        else:
            def apply(r):
                candidate={**self.recipes,k:r}
                calculate(*self.data,self.goals,candidate)
                self.recipes=candidate
                self.render()
            def route():
                r=item_details(k)['craft']
                if not r:raise ValueError('No processing recipe. Check gathering or vendor details under My tasks.')
                return r
            self.run(route,apply,'Checking crafting inputs…')

    def open_node(self,row,column):
        if self.mode.currentText() not in ('Gather','My tasks'):return
        cell=self.table.item(row,0)
        target=cell.data(Qt.UserRole) if cell else None
        if not target:return
        key,source=target
        choices=source.get('choices',[source])
        if all(x.get('node') for x in choices):
            self.begin_sites(choices)
            return
        def resolve():
            data=item_details(key)
            file=ROOT/'recipes'/(key.replace('cargo:','cargo-').replace('item:','')+'.json')
            file.write_text(json.dumps(data))
            by_name={s['site']:s for s in data['gather'] if s.get('node')}
            return [s if s.get('node') else by_name[s['site']] for s in choices
                    if s.get('node') or s['site'] in by_name]
        self.run(resolve,self.begin_sites,'Checking map sources…')

    def begin_sites(self,choices):
        self.sites={int(s['node'])*(-1 if s.get('creature') else 1):s for s in choices}
        self.site_picker.clear()
        self.site_picker.hide()
        self.show_node(next(iter(self.sites.values()),None))

    def change_site(self,index):
        if index>=0:self.show_node(self.site_picker.itemData(index))

    def read_markers(self):
        if not self.map_open:
            self.marker_timer.stop()
            return
        try:
            report=json.loads(self.marker_file.read_text())
        except (ValueError,OSError):
            report={}
        if report.get('Revision')!=self.revision:
            if time.monotonic()-self.started>20:self.node_label.setText('Map data unavailable · retry')
            return
        elapsed=time.monotonic()-self.started
        if report==self.previous and not (report['found'] and self.current_site not in report['found'] and elapsed>12):
            if not report['found'] and len(report['known'])<len(self.sites) and time.monotonic()-self.started>30:
                self.node_label.setText('No locations confirmed · click task to retry')
            return
        if self.site_picker.view().isVisible() and self.previous and self.previous["Region"]==report["Region"]:return
        self.previous=report
        found=[k for k in self.sites if k in report['found']]
        region='R'+str(report['Region'])
        if self.current_site not in found and found and (self.current_site in report['known'] or time.monotonic()-self.started>12):
            self.show_node(self.sites[found[0]])
            return
        self.site_picker.clear()
        for k in found:
            self.site_picker.addItem(self.sites[k]['site'],self.sites[k])
        self.site_picker.setVisible(len(found)>1 and self.current_site in found)
        if self.current_site in found:
            self.site_picker.setCurrentIndex(found.index(self.current_site))
            self.node_label.setText(region if len(found)>1 else self.sites[found[0]]['site']+'  ·  '+region)
        elif not found and len(report['known'])==len(self.sites):
            self.node_label.setText('No mapped sources in '+region)
            self.detail.setText('Bitjita has no locations for this item in '+region+'.')
        else:
            self.node_label.setText('Checking locations  ·  '+region)

    def slide_frame(self,height):
        self.drawer.setFixedHeight(height)
        if self.lift and not self.isMaximized():
            offset=round(self.lift*height/self.open_height)
            self.setGeometry(self.geometry().x(),self.origin_y-offset,self.width(),self.origin_h+offset)

    def slide_done(self):
        if not self.map_open:
            self.drawer.hide()
            self.planner_header.setVisible(not self.compact)

    def slide_map(self,opening):
        self.slide.stop()
        if opening and self.drawer.isHidden():
            self.origin_y,self.origin_h=self.geometry().y(),self.height()
            area=self.screen().availableGeometry()
            self.lift=0 if self.isMaximized() else min(265,max(0,self.frameGeometry().top()-area.top()-4))
            self.open_height=min(400,max(190,self.height()+self.lift-(355 if self.compact else 475)))
            self.planner_header.hide()
            self.drawer.show()
        elif not opening:
            self.lift=round(self.lift*self.drawer.height()/self.open_height)
            self.open_height=max(1,self.drawer.height())
            self.origin_y=self.geometry().y()+self.lift
            self.origin_h=self.height()-self.lift
        self.map_open=opening
        self.slide.setStartValue(self.drawer.height())
        self.slide.setEndValue(self.open_height if opening else 0)
        self.slide.start()

    def hide_map(self):
        if self.map_open:self.slide_map(False)

    def show_node(self,source):
        if self.compact:self.hint.setText('Pinned  ·  '+self.stamp.text())
        if not source:
            self.hide_map()
            self.detail.setText('No mapped node for this source. Try Scan ingredients.')
            return
        folder=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).parent/'dist'
        exe=folder/'AtlasMap.exe'
        player={} if self.demo else self.profile or {}
        self.current_site=int(source['node'])*(-1 if source.get('creature') else 1)
        self.revision=time.time_ns()
        self.started=time.monotonic()
        self.previous=None
        payload=dict(Options=list(self.sites),Node=int(source['node']),Creature=bool(source.get('creature')),Site=source['site'],Tier=int(source.get('tier') or 0),
                     Region=int(self.raw[0]['regionId']),Player=str(player.get('pid','')),
                     Name=player.get('name',''),Revision=self.revision)
        try:
            self.target_file.parent.mkdir(parents=True,exist_ok=True)
            temp=self.target_file.with_suffix('.tmp')
            temp.write_text(json.dumps(payload))
            temp.replace(self.target_file)
            self.node_label.setText('Checking locations…')
            self.marker_timer.start(300)
            self.site_picker.setToolTip(source['site']+' · '+source.get('tool',''))
            if not self.map_open:self.slide_map(True)
            if self.map_process is None or self.map_process.poll() is not None:
                self.map_process=subprocess.Popen([str(exe),str(os.getpid()),str(int(self.map_host.winId()))])
            req=', '.join(f'{skill} {level}' for _,level,skill in source.get('req',[]))
            self.detail.setText('  ·  '.join(filter(None,['Map  •  '+source['site'],req,source.get('tool'),
                f"{source['chance']:.2%} per effort" if source.get('chance') else ('Wild spawn' if source.get('creature') else 'Yield varies')])))
        except OSError as exc:
            self.detail.setText('Keep AtlasMap.exe beside BitClaimAtlas.exe. '+str(exc))

    def closeEvent(self,event):
        self.auto_timer.stop()
        self.stock_poll.stop()
        if self.map_process and self.map_process.poll() is None:self.map_process.terminate()
        self.target_file.unlink(missing_ok=True)
        self.marker_file.unlink(missing_ok=True)
        super().closeEvent(event)

    def current(self):
        i=self.table.currentRow()
        if i>=0 and i<len(self.keys):return self.keys[i]

    def describe(self,*args):
        if self.mode.currentText()!='Claim plan':
            i=self.table.currentRow()
            if 0<=i<len(getattr(self,'display_details',[])):
                msg=self.display_details[i]
                if self.compact and self.mode.currentText() in ('My tasks','Craft','Gather') and self.table.item(i,3):
                    msg='Level '+self.table.item(i,3).text()+'   /   '+msg
                self.detail.setText(msg[:175]+('…' if len(msg)>175 else ''))
                self.detail.setToolTip(msg)
            return
        k=self.current()
        if not k:
            self.detail.setText('Select a material to locate stock or plan a craft.')
            self.craft.setEnabled(False)
            return
        loc='  ·  '.join(f'{n} × {q:,}' for n,q in self.locations[k].items() if q)
        msg=loc or 'No stock recorded in unlocked slots.'
        if k in self.jobs:
            req=self.recipes[k].get('req',[])
            if req and self.profile:
                msg=' · '.join(f"{name} {self.profile['levels'].get(i,'?')} / {level} required" for i,level,name in req)+'   /   '+msg
            times,station=self.jobs[k]
            prefix='Estimated ' if self.recipes[k].get('variable') else ''
            other=''.join(f" + {n} from {next(iter(a['names'].values()))}" for n,a in self.jobs.extra.get(k,[]))
            msg=f'{prefix}{times:,} crafts at {station}{other}   /   '+msg
        self.detail.setToolTip(msg)
        self.detail.setText(msg[:165]+('…' if len(msg)>165 else ''))
        self.craft.setText('Collapse recipe' if k in self.recipes else 'Break into ingredients')
        self.craft.setEnabled(k.startswith('item:') and self.need[k]>self.stock[k])

    def personal_view(self,mode):
        self.table.setRowCount(0)
        self.keys=[]
        self.personal=[]
        if mode=='Inventory':
            headers=['Material','Bags','Cache','Vehicles','House','Claim','Total']
            q=self.filtertext.text().strip().casefold()
            for k in sorted(self.counts,key=lambda x:self.labels.get(x,x)):
                name=self.labels.get(k,k)
                if q not in name.casefold():continue
                values=self.counts[k]
                loc='  ·  '.join(f'{n} × {v:,}' for n,v in self.locations[k].items())
                self.personal.append(([name]+[format(values[x],',') for x in ('Bags','Cache','Vehicles','House','Claim')]+[format(sum(values.values()),',')],loc))
            self.summary.setText(f'Inventory   /   {len(self.personal)} materials')
        elif mode=='Skill levels':
            headers=['Skill','Level','','','']
            for i,n in sorted(self.profile['names'].items(),key=lambda x:x[1]):
                self.personal.append(([n,str(self.profile['levels'].get(i,'—')),'','',''],
                    'Levels reported by Bitjita. Missing skills are excluded from personal tasks.'))
            self.summary.setText(self.profile['name']+'  /  Skills')
        else:
            headers=['Step  /  Output ← Input','Qty¹','Skill','You / Min','Action']
            plan=tasks(self.data,self.goals,self.recipes,self.profile,ROOT,self.yields.currentIndex()==0)
            wanted=self.profession.currentText()
            self.profession.blockSignals(True)
            self.profession.clear()
            self.profession.addItems(['All professions']+sorted({f[2].split('  T')[0] for _,_,f,_ in plan}))
            if wanted and self.profession.findText(wanted)<0 and self.mode.currentText()==getattr(self,'last_mode',None):
                self.profession.addItem(wanted)
            self.profession.setCurrentIndex(max(0,self.profession.findText(wanted)))
            self.profession.blockSignals(False)
            wanted=self.profession.currentText()
            query=self.filtertext.text().strip().casefold()
            selected=self.phase.currentData()
            self.phase.clear()
            self.phase.addItem('All waves',None)
            self.mine.setVisible(mode=='My tasks')
            choices={}
            self.stage_rows=[]
            for stage,mine,fields,detail in plan:
                action=fields[-1]
                if self.profession.currentIndex() and fields[2].split('  T')[0]!=wanted:continue
                if query and query not in (' '.join(fields)+' '+detail).casefold():continue
                if mode!='My tasks' and (('Craft' if action=='Partial' else action)!=mode or not mine):continue
                if mode=='My tasks' and self.mine.isChecked() and not mine:continue
                title={'Craft':'Craft','Research':'Research','Build':'Build'}.get(action,'Gather & source')
                if stage==1 and action not in ('Research','Build'):title='Start now'
                choices[stage]=f'Wave {stage}  ·  {title}'
                self.stage_rows.append((stage,mine,fields,detail))
            for stage,title in choices.items():self.phase.addItem(title,stage)
            self.phase.setCurrentIndex(max(0,self.phase.findData(selected)))
            selected=self.phase.currentData()
            self.stage_rows=[x for x in self.stage_rows if not selected or x[0]==selected]
            for stage,mine,fields,detail in self.stage_rows:
                self.personal.append((fields,f'Wave {stage}   /   '+detail))
            unknown=sum(x[2][-1]=='Scan' for x in plan)
            count=len(self.personal)
            matches=sum(x[1] for x in self.stage_rows)
            total=f"{count} step"+('s' if count!=1 else '')
            matched=f"{matches} skill match"+('es' if matches!=1 else '')
            self.summary.setText(total+'   ·   '+matched+(f'   ·   {unknown} unchecked' if unknown else ''))
        self.table.setHorizontalHeaderLabels(headers)
        self.lines=[]
        self.detail.setText('No inventory matches.' if mode=='Inventory' else 'No matches yet. Scan ingredients or check the claim plan.')
        timeline=mode in ('My tasks','Craft','Gather')
        prev=None
        offset=0
        self.display_details=[]
        for i,(fields,detail) in enumerate(self.personal):
            if timeline:
                stage,mine,_,_=self.stage_rows[i]
                if prev!=stage:
                    prev=stage
                    title=choices[stage]
                    self.lines.append(title)
                    self.table.insertRow(i+offset)
                    heading=QTableWidgetItem('  '+title)
                    heading.setBackground(QColor('#284354'))
                    heading.setForeground(QColor('#c5e6fa'))
                    heading.setFlags(Qt.ItemIsEnabled)
                    self.table.setItem(i+offset,0,heading)
                    self.table.setSpan(i+offset,0,1,5)
                    self.display_details.append(title)
                    offset+=1
            i+=offset
            self.display_details.append(detail)
            owner=('You' if mine else 'Team')+'  |  ' if timeline else ''
            self.lines.append(owner+'  |  '.join(fields)+'  •  '+detail)
            self.table.insertRow(i)
            if timeline and len(fields[0])>32:self.table.setRowHeight(i,46)
            for j,value in enumerate(fields):
                cell=QTableWidgetItem(value)
                cell.setToolTip(detail if j==0 else value)
                if hasattr(fields,'target'):
                    cell.setToolTip('Click for map · '+detail)
                    if j==0:cell.setData(Qt.UserRole,fields.target)
                    if j==4:cell.setText('↗ Map' if self.compact else 'Gather ↗')
                if timeline and j==2:
                    color={'Fishing':'#72e6f5','Foraging':'#92e4a4','Mining':'#bbcde4','Scholar':'#d8b5ff','Hunting':'#ffa192','Farming':'#ffda86'}.get(value.split('  T')[0],'#e8f0f4')
                    cell.setForeground(QColor(color))
                if j==len(fields)-1:
                    color='#70dfbd'
                    if timeline and not mine:color='#ffca81'
                    cell.setForeground(QColor(color))
                self.table.setItem(i,j,cell)
        if self.personal:self.table.setCurrentCell(1 if timeline else 0,0)
        self.table.scrollToTop()
        self.describe()

    def render(self):
        if not self.data:return
        self.table.clearSpans()
        self.list.clear()
        for g in self.goals:self.list.addItem((str(g['qty'])+' × ' if 'qty' in g else '')+g['name'])
        routes={k:yield_route(r,self.yields.currentIndex()==0) for k,r in self.recipes.items()}
        self.need,self.stock,self.names,self.locations,self.jobs,steps=calculate(*self.data,self.goals,routes)
        route=' → '.join(steps)
        self.steps.setToolTip(route)
        self.steps.setText('Research order\n'+(route[:100] or 'No research planned'))
        mode=self.mode.currentText()
        if not self.profile and mode not in ('Claim plan','Inventory'):
            self.mode.setCurrentText('Claim plan')
            self.status.setText('Load a focused player to view skill matches.')
            return
        if getattr(self,'last_mode',None)!=mode:
            self.filtertext.blockSignals(True)
            self.filtertext.clear()
            self.filtertext.blockSignals(False)
        self.filtertext.setVisible(mode in ('Inventory','My tasks','Gather','Craft'))
        self.filtertext.setPlaceholderText('Filter inventory…' if mode=='Inventory' else 'Find item or source…')
        self.timeline.setVisible(mode in ('My tasks','Gather','Craft'))
        self.legend.setText('¹ Craft qty = batches   ·   ~ estimate   ·   Mint = you   ·   Gold = team' if mode in ('My tasks','Gather','Craft') else 'Stock excludes locked slots')
        if getattr(self,'last_mode',None)!=mode:self.phase.setCurrentIndex(0)
        self.last_mode=mode
        normal=mode=='Claim plan'
        self.bar.setVisible(normal)
        self.missing.setVisible(normal)
        self.craft.setVisible(normal)
        self.table.setColumnCount(7 if mode=='Inventory' else 5)
        self.table.setHorizontalHeaderLabels(['Material','Need','In stock','Short','Action'])
        for i,width in enumerate((79,90,78,104) if normal else (72,116,90,72),1):
            self.table.setColumnHidden(i,mode=='Skill levels' and i>1)
            self.table.setColumnWidth(i,width)
        self.table.setRowCount(0)
        self.keys=[]
        ordered=sorted(self.need,key=lambda k:(self.need[k]<=self.stock[k],self.names[k]))
        ready=sum(self.need[k]<=self.stock[k] for k in ordered)
        self.summary.setText(f'Materials    {ready} / {len(ordered)} covered')
        self.bar.setValue(round(100*ready/max(1,len(ordered))))
        self.lines=[]
        for k in ordered:
            short=max(0,self.need[k]-self.stock[k])
            action='Covered' if not short else 'Craft' if k in self.jobs else 'Needed'
            if short:self.lines.append(f'{action}  {short:,} × {self.names[k]}')
            if k in self.jobs and self.jobs.extra.get(k):
                for n,alt in self.jobs.extra[k]:
                    self.lines.append(f"Use {n:,} batches of "+next(iter(alt['names'].values())))
            if self.missing.isChecked() and not short:continue
            i=len(self.keys)
            self.keys.append(k)
            self.table.insertRow(i)
            for j,val in enumerate([self.names[k],f'{self.need[k]:,}',f'{self.stock[k]:,}',f'{short:,}',action]):
                cell=QTableWidgetItem(val)
                cell.setToolTip(val)
                if j in (1,2,3):cell.setTextAlignment(Qt.AlignCenter)
                if j>=3:cell.setForeground(QColor('#ffca81' if short else '#70dfbd'))
                self.table.setItem(i,j,cell)
        if self.keys:self.table.setCurrentCell(0,0)
        self.describe()
        if not normal:self.personal_view(mode)
        self.refresh_overlay()
        if not self.demo:
            self.state['profile']=self.profile
            self.state['mode']=mode
            self.state['yield_mode']=self.yields.currentIndex()
            self.state['last']=self.cid
            self.state[self.cid]=dict(goals=self.goals,recipes=self.recipes)
            ROOT.mkdir(parents=True,exist_ok=True)
            tmp=self.file.with_suffix('.tmp')
            try:
                tmp.write_text(json.dumps(self.state))
                tmp.replace(self.file)
            except OSError:
                self.status.setText('Cannot save locally. Changes will only last this session.')

    def open_reference(self):
        if not self.data:return
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from urllib.parse import urlencode
        needs=calculate(*self.data,self.goals,{})[0]
        shopping=','.join(('i.' if k.startswith('item:') else 'c.')+k.split(':')[1]+':'+str(n)
                         for k,n in needs.items() if k!='supplies')
        if not shopping:
            self.status.setText('Add a goal with material costs first.')
            return
        fragment=urlencode(dict(claimIds=self.cid,shopping=shopping))
        QDesktopServices.openUrl(QUrl('https://bitcraftsync.app/#'+fragment))

    def copy(self):
        if not self.data:return
        header=[self.title.text()]
        if self.mode.currentText()=='Claim plan':header.append(self.steps.text())
        QApplication.clipboard().setText('\n'.join(header+self.lines))
        self.status.setText('Copied the current list to the clipboard.')


if __name__=='__main__':
    app_identity()
    app=QApplication(sys.argv)
    app.setWindowIcon(QIcon(str(ICON)))
    app.setStyle('Fusion')
    app.setStyleSheet(CSS)
    window=Window()
    window.show()
    sys.exit(app.exec())

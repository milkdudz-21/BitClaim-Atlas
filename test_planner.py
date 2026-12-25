import unittest
from graphlib import CycleError
from planner import calculate


def item(i,n):
    return dict(item_id=i,item_type='item',quantity=n)


class PlanningTests(unittest.TestCase):
    def test_shared_stock(self):
        inv={'buildings':[dict(buildingName='Depot',inventory=[
            dict(contents=item(1,3)),dict(contents=item(2,8),locked=True)])]}
        goals=[dict(inputs=[item(1,5),item(2,1)],qty=2,names={},tech=[])]
        recipes={'item:1':dict(inputs=[item(2,4)],output=2,names={},station='Bench')}
        need,stock,_,_,jobs,_=calculate({'supplies':0},[],inv,goals,recipes)
        self.assertEqual(jobs['item:1'][0],4)
        self.assertEqual(need['item:2'],18)
        self.assertEqual(stock['item:2'],0)

    def test_shared_research(self):
        techs=[dict(id=str(i),name=str(i),isResearched=False,requirements=[1] if i>1 else [],
                    cannotBeResearched=False,input=[],items=[],suppliesCost='50') for i in (1,2,3)]
        need,*_=calculate({'supplies':500},techs,{'buildings':[]},[dict(tid='2'),dict(tid='3')],{})
        self.assertEqual(need['supplies'],150)

    def test_cycle(self):
        with self.assertRaises(CycleError):
            calculate({'supplies':0},[],{'buildings':[]},[],
                      {'item:1':dict(inputs=[item(1,1)])})

class PlayerTests(unittest.TestCase):
    def test_skill_limits(self):
        from focus import eligible
        p={'levels':{'7':37,'2':62}}
        self.assertTrue(eligible([('2',53,'Forestry')],p))
        self.assertFalse(eligible([('2',53,'Forestry'),('7',50,'Scholar')],p))
        self.assertFalse(eligible([('22',1,'Unknown')],p))

    def test_storage_overlap(self):
        from storage import combine
        crate=dict(entityId='4',buildingName='Chest',inventory=[dict(contents=item(1,7))])
        bag=dict(entityId='5',ownerEntityId='6',inventoryName='Inventory',
                 pockets=[dict(contents=dict(itemId=1,itemType=0,quantity=2))])
        stash=dict(bag,entityId='7',inventoryName='Settlement Stash')
        sources={'Bags':[dict(inventories=[bag,stash])],'House':[dict(inventories=[crate])]}
        merged,_,counts=combine(({'supplies':0},[],dict(buildings=[crate])),sources,'6')
        self.assertEqual(counts['item:1'],{'Bags':2,'House':7})
        self.assertEqual(calculate(*merged,[],{})[1]['item:1'],9)

class OrderTests(unittest.TestCase):
    def test_chain_and_team(self):
        from focus import ordered_tasks
        data=({'supplies':100},[dict(id='1',name='Upgrade',isResearched=False,
              requirements=[],cannotBeResearched=False,input=[item(3,2)],items=[dict(itemId=3,name='Book')],
              suppliesCost='10')],{'buildings':[]})
        routes={'item:3':dict(inputs=[item(2,2)],names={'2':'Paper'},station='Desk',output=1,
                              req=[('7',50,'Scholar')]),
                'item:2':dict(inputs=[item(1,3)],names={'1':'Logs'},station='Mill',output=1,
                              req=[('3',1,'Carpentry')])}
        info={'item:1':dict(gather=[dict(req=[('2',2,'Forestry')],site='Tree',node=902)])}
        player=dict(levels={'7':37,'2':62,'3':55})
        plan=ordered_tasks(data,[dict(tid='1')],routes,info,player)
        self.assertEqual([x[0] for x in plan],[1,2,3,4])
        self.assertEqual([x[1] for x in plan],[True,True,False,False])
        self.assertEqual([x[2][1] for x in plan],['12','4','2','1'])
        self.assertIn('After #2',plan[2][3])
        self.assertIn('#2 Paper',plan[0][3])
        key,source=plan[0][2].target
        self.assertEqual((key,source['node']),('item:1',902))
        self.assertFalse(hasattr(plan[1][2],'target'))
        self.assertEqual(plan[-1][2][-1],'Research')
        data[2]['buildings'].append(dict(buildingName='Depot',inventory=[dict(contents=item(2,4))]))
        plan=ordered_tasks(data,[dict(tid='1')],routes,info,player)
        self.assertEqual([x[2][-1] for x in plan],['Craft','Research'])

class SourceTests(unittest.TestCase):
    def test_hunting_maps_only_wild_creatures(self):
        from focus import map_sources
        cases={'Sagi Bird':[2],'Nubi Goat':[5],'Cervus':[7,8,42],'Scrofa':[10,11],
               'Ox':[13],'Yagi Goat':[6],'Jungle Terrorbird':[15],'Elder Scrofa':[12],
               'Tundra Ox':[14],'Desert Terrorbird':[16]}
        for animal,ids in cases.items():
            for old in [{},{'node':1683689794}]:
                sites=map_sources([dict(old,site='Snap Trapped '+animal)])
                self.assertEqual([s['node'] for s in sites],ids)
                self.assertTrue(all(s['creature'] and 'Trapped' not in s['site'] for s in sites))
        self.assertEqual(map_sources([dict(site='Snap Trapped Unknown')]),[])

    def test_secondary_drop_sources(self):
        from focus import map_sources
        for preferred,other in [('Daisy','Lavender Cluster'),('White Lily','Tier 10 Flower'),
                ('Mature Beech Tree','Basic Tree Treasure Stash'),('Ficus Tree','Pristine Hexite Infused Tree'),
                ('Wisteria Tree','Tier 10 Tree'),('Fine Quarry Rock','Cracked Fine Quarry Rock'),
                ('Elenvar Vein','Elenvar Vein Interior')]:
            sites=[dict(site=other,node=10),dict(site=preferred,node=20)]
            self.assertEqual(map_sources(sites),sites[::-1])
            self.assertEqual(map_sources(sites[:1]),sites[:1])

    def test_unbaited_ocean_targets(self):
        from focus import OCEAN_TARGETS, map_sources
        self.assertEqual(len(OCEAN_TARGETS),10)
        self.assertEqual({r['tier'] for r in OCEAN_TARGETS.values()},set(range(1,11)))
        for name in OCEAN_TARGETS:
            old=dict(site=name,tool='Rod',chance=.02)
            mapped=map_sources([old])[0]
            self.assertTrue(mapped['site'].startswith('School Of '))
            self.assertEqual(mapped['chance'],old['chance'])
            self.assertNotIn('node',old)
        for name,node,target in [('Azure Centro',4110003,4110002),('Murky Oxy',509854054,2390533)]:
            mapped=map_sources([dict(site='Frenzied School Of '+name,node=node)])[0]
            self.assertEqual(mapped['node'],target)
            self.assertEqual(map_sources([mapped]),[mapped])

    def test_stone_carving_sites(self):
        from focus import map_sources
        for name, node in [('Rough',140),('Simple',141)]:
            sites=[dict(site='Full Basic Surveyor'),dict(site=name+' Ancient Artifacts'),
                   dict(site=name+' Hieroglyphs',node=node)]
            self.assertEqual(map_sources(sites),[sites[2],sites[1]])
            del sites[2]['node']
            self.assertEqual(map_sources(sites)[0]['site'],name+' Hieroglyphs')
        fish=[dict(site='School of fish')]
        self.assertEqual(map_sources(fish),fish)


    def test_cargo_labels(self):
        from planner import label_for
        for raw,name in [(1632765422,'Exquisite Plant Roots'),(3003,'Elenvar Ore Chunk')]:
            labels={str(raw+4294967295):name}
            self.assertEqual(label_for(labels,dict(item_id=raw,item_type='cargo')),name)

    def test_item_list_and_expected_output(self):
        from unittest.mock import patch
        from focus import describe
        row=dict(name='Process Rocky Minni',targetId=5110012,outputQuantity=.1,chance=.1,
                 craftedItemStacks=[item(5220019,1)],consumedItemStacks=[item(5110016,1)],
                 consumedItems=[dict(id=5110016,name='Rocky Minni')])
        with patch('focus.api',return_value=dict(craftingRecipes=[row])):
            route=describe('item:5110012')['craft']
        self.assertTrue(route['variable'])
        goals=[dict(inputs=[item(5110012,46)],qty=1,names={},tech=[])]
        need,*_=calculate({'supplies':0},[],{'buildings':[]},goals,{'item:5110012':route})
        self.assertEqual(need['item:5110016'],460)

    def test_stocked_alternative_and_partial_batches(self):
        from focus import ordered_tasks
        alt=dict(inputs=[item(1,1)],names={'1':'Dolo'},output=.5,station='Dock',req=[])
        primary=dict(inputs=[item(2,1)],names={'2':'Gorbu'},output=1.5,station='Dock',
                     substitutes=[alt],req=[],variable=True)
        data=({'supplies':0},[],{'buildings':[dict(buildingName='Depot',inventory=[
            dict(contents=item(1,8)),dict(contents=item(2,2))])]})
        goals=[dict(inputs=[item(3,13)],qty=1,names={'3':'Oil'},tech=[],shopping=True)]
        rows=ordered_tasks(data,goals,{'item:3':primary},{},dict(levels={}))
        self.assertEqual([r[2][1] for r in rows],['~4','8','2','~4'])
        self.assertEqual([r[0] for r in rows],[1,1,1,2])

    def test_link(self):
        from planner import linked_plan,link_goals
        claim,items=linked_plan('https://bitcraftsync.app/#claimIds=123&shopping=i.99%3A70%2Ci.88%3A5625')
        self.assertEqual(claim,'123')
        t=dict(name='Upgrade',id=1,isResearched=False,cannotBeResearched=False,
               input=[item(88,5625),item(99,70)])
        self.assertEqual(link_goals([t],items),[dict(name='Upgrade',tid='1')])
        with self.assertRaises(ValueError):linked_plan('https://example.org/#claimIds=123&shopping=i.99:70')

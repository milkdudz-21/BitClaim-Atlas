import unittest
from unittest.mock import patch
from storage import personal_stock, combine


class CacheTests(unittest.TestCase):
    def test_cache_ownership_filters_and_duplicates(self):
        stack = dict(itemId=12, itemType=0, quantity=7)
        cache = dict(entityId='1', playerOwnerEntityId='8', ownerEntityId='9',
                     inventoryName="Example's Personal Cache (II)",
                     pockets=[dict(contents=stack), dict(contents=stack, locked=True)])
        doc = dict(inventories=[cache, dict(cache, entityId='2', playerOwnerEntityId='7'),
                                dict(cache, entityId='3', inventoryName='Settlement Stash')])
        with patch('storage.api', side_effect=[doc, []]):
            sources, failed = personal_stock('8')
        self.assertFalse(failed)
        data = ({}, [], dict(buildings=[]))
        sources['Cache'].append(doc)
        self.assertEqual(combine(data, sources, '8')[2]['item:12'], {'Cache': 7})
        del sources['Cache']
        self.assertFalse(combine(data, sources, '8')[2])

class VehicleTests(unittest.TestCase):
    def test_vehicle_variants_count_together(self):
        names=['Cart','Cart I','Cart II','Cart III','Cart (I)','Cart (II)','Cart (III)',
               'Rickshaw Cart',"Trader's Cart",'Handcart','Wagon','Wagon (I)','Wagon (II)',
               'Wagon (III)','Wagon II','Wagon III','Wagon 3','Titan Cart','Raft (I)','Skiff (IV)','Clipper (I)','Clipper II',
               'Ship (III)','Fishing Boat 2','Boat','Rowboat']
        def pocket(kind,locked=False):
            return dict(contents=dict(itemId=2,itemType=kind,quantity=3),locked=locked)
        rows=[dict(entityId=str(i),playerOwnerEntityId='8',inventoryName="Example's "+name,
                   pockets=[pocket(0),pocket(1),pocket(0,True)]) for i,name in enumerate(names)]
        rows.extend([rows[0],dict(rows[0],entityId='101',playerOwnerEntityId='9',inventoryName='Clipper (I)'),
                     dict(rows[0],entityId='104',inventoryName='Ship Parts'),
                     dict(rows[0],entityId='102',inventoryName='Cart Wheel Set'),
                     dict(rows[0],entityId='103',buildingName='Settlement Stash')])
        with patch('storage.api',side_effect=[dict(inventories=rows),[]]):
            sources,failed=personal_stock('8')
        self.assertFalse(failed)
        data=({},[],dict(buildings=[dict(entityId='0',buildingName='Cart',inventory=[])]))
        combined,_,counts=combine(data,sources,'8')
        self.assertEqual(len(combined[2]['buildings']),len(names))
        for key in ['cargo:2','item:2']:
            self.assertEqual(counts[key],{'Vehicles':3*len(names)})
        del sources['Vehicles']
        self.assertFalse(combine(data,sources,'8')[2])

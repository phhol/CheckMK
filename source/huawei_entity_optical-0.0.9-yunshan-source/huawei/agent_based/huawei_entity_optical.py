#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# License: GNU General Public License v2
# SPDX-License-Identifier: GPL-2.0-or-later
# Fork modifications: Philipp H., 2026-12-02
# Upstream: https://thl-cmk.hopto.org/checkmk/huawei/huawei_entity_optical
#
# Author: thl-cmk[at]outlook[dot]com
# URL   : https://thl-cmk.hopto.org
# Date  : 2020-07-06
# File  : cmk_addons/plugins/huawei/agent_based/huawei_entity_optical.py

# monitor Huawei optical modules

# 2020-07-11: name changed from huawei_switch_optical to huawei_entity_optical
# 2022-04-18: rewritten for CMK 2.0
# 2022-04-19: optimized  parse function
# 2022-10-23: fixed warning on upgrade "non-empty params vanished" for tx_power and rx_power
# 2023-06-03: moved gui files to ~/local/lib/chek_mk/gui/plugins/...
# 2025-12-11: fixed: wrong import for check_temperature in CMK2.4

# sample snmpwalk
#
# .1.3.6.1.2.1.47.1.1.1.1.7.67108867 = STRING: 'Quidway S5700 Routing Switch'
# .1.3.6.1.2.1.47.1.1.1.1.7.67108869 = STRING: 'Board slot 0'
# .1.3.6.1.2.1.47.1.1.1.1.7.67108873 = STRING: 'MPU Board 0'
# .1.3.6.1.2.1.47.1.1.1.1.7.67125260 = STRING: 'Card slot 0/1'
# .1.3.6.1.2.1.47.1.1.1.1.7.67125261 = STRING: 'ES510X4SA Card 0/1'
# .1.3.6.1.2.1.47.1.1.1.1.7.67125326 = STRING: 'XGigabitEthernet0/1/1'
# .1.3.6.1.2.1.47.1.1.1.1.7.67125390 = STRING: 'XGigabitEthernet0/1/2'
# .1.3.6.1.2.1.47.1.1.1.1.7.67125454 = STRING: 'XGigabitEthernet0/1/3'
# .1.3.6.1.2.1.47.1.1.1.1.7.67125518 = STRING: 'XGigabitEthernet0/1/4'
# .1.3.6.1.2.1.47.1.1.1.1.7.67141644 = STRING: 'Card slot 0/2'
# .1.3.6.1.2.1.47.1.1.1.1.7.67158028 = STRING: 'Card slot 0/3'
# .1.3.6.1.2.1.47.1.1.1.1.7.67174412 = STRING: 'Card slot 0/4'
# .1.3.6.1.2.1.47.1.1.1.1.7.67174413 = STRING: 'POWER Card 0/4'
# .1.3.6.1.2.1.47.1.1.1.1.7.67190796 = STRING: 'Card slot 0/5'
# .1.3.6.1.2.1.47.1.1.1.1.7.67190797 = STRING: 'POWER Card 0/5'
# .1.3.6.1.2.1.47.1.1.1.1.7.67207180 = STRING: 'Card slot 0/6'
# .1.3.6.1.2.1.47.1.1.1.1.7.67223564 = STRING: 'Card slot 0/7'
# .1.3.6.1.2.1.47.1.1.1.1.7.67239948 = STRING: 'Card slot 0/8'
# .1.3.6.1.2.1.47.1.1.1.1.7.67272782 = STRING: 'MEth0/0/1'
# .1.3.6.1.2.1.47.1.1.1.1.7.67305550 = STRING: 'GigabitEthernet0/0/1'
# .1.3.6.1.2.1.47.1.1.1.1.7.67305614 = STRING: 'GigabitEthernet0/0/2'
# .1.3.6.1.2.1.47.1.1.1.1.7.67305678 = STRING: 'GigabitEthernet0/0/3'
# .1.3.6.1.2.1.47.1.1.1.1.7.67305742 = STRING: 'GigabitEthernet0/0/4'
# .1.3.6.1.2.1.47.1.1.1.1.7.67305806 = STRING: 'GigabitEthernet0/0/5'
# .1.3.6.1.2.1.47.1.1.1.1.7.67305870 = STRING: 'GigabitEthernet0/0/6'
# .1.3.6.1.2.1.47.1.1.1.1.7.67305934 = STRING: 'GigabitEthernet0/0/7'
# .1.3.6.1.2.1.47.1.1.1.1.7.67305998 = STRING: 'GigabitEthernet0/0/8'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306062 = STRING: 'GigabitEthernet0/0/9'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306126 = STRING: 'GigabitEthernet0/0/10'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306190 = STRING: 'GigabitEthernet0/0/11'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306254 = STRING: 'GigabitEthernet0/0/12'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306318 = STRING: 'GigabitEthernet0/0/13'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306382 = STRING: 'GigabitEthernet0/0/14'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306446 = STRING: 'GigabitEthernet0/0/15'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306510 = STRING: 'GigabitEthernet0/0/16'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306574 = STRING: 'GigabitEthernet0/0/17'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306638 = STRING: 'GigabitEthernet0/0/18'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306702 = STRING: 'GigabitEthernet0/0/19'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306766 = STRING: 'GigabitEthernet0/0/20'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306830 = STRING: 'GigabitEthernet0/0/21'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306894 = STRING: 'GigabitEthernet0/0/22'
# .1.3.6.1.2.1.47.1.1.1.1.7.67306958 = STRING: 'GigabitEthernet0/0/23'
# .1.3.6.1.2.1.47.1.1.1.1.7.67307022 = STRING: 'GigabitEthernet0/0/24'
# .1.3.6.1.2.1.47.1.1.1.1.7.67371013 = STRING: 'Board slot 1'
# .1.3.6.1.2.1.47.1.1.1.1.7.67633157 = STRING: 'Board slot 2'
# .1.3.6.1.2.1.47.1.1.1.1.7.67895301 = STRING: 'Board slot 3'
# .1.3.6.1.2.1.47.1.1.1.1.7.68157445 = STRING: 'Board slot 4'
# .1.3.6.1.2.1.47.1.1.1.1.7.68419589 = STRING: 'Board slot 5'
# .1.3.6.1.2.1.47.1.1.1.1.7.68681733 = STRING: 'Board slot 6'
# .1.3.6.1.2.1.47.1.1.1.1.7.68943877 = STRING: 'Board slot 7'
# .1.3.6.1.2.1.47.1.1.1.1.7.69206021 = STRING: 'Board slot 8'
#
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67125326 = INTEGER: 63
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67125390 = INTEGER: 52
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67125454 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67125518 = INTEGER: 50
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67272782 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67305550 = INTEGER: 55
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67305614 = INTEGER: 51
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67305678 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67305742 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67305806 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67305870 = INTEGER: 49
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67305934 = INTEGER: 53
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67305998 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306062 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306126 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306190 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306254 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306318 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306382 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306446 = INTEGER: 65
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306510 = INTEGER: 62
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306574 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306638 = INTEGER: 51
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306702 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306766 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306830 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306894 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67306958 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5.67307022 = INTEGER: -255
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67125326 = INTEGER: 3339
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67125390 = INTEGER: 3302
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67125454 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67125518 = INTEGER: 3302
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67272782 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67305550 = INTEGER: 3263
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67305614 = INTEGER: 3283
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67305678 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67305742 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67305806 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67305870 = INTEGER: 3275
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67305934 = INTEGER: 3276
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67305998 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306062 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306126 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306190 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306254 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306318 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306382 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306446 = INTEGER: 3211
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306510 = INTEGER: 3207
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306574 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306638 = INTEGER: 3280
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306702 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306766 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306830 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306894 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67306958 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.6.67307022 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67125326 = INTEGER: 26912
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67125390 = INTEGER: 34320
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67125454 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67125518 = INTEGER: 36480
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67272782 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67305550 = INTEGER: 15672
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67305614 = INTEGER: 12302
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67305678 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67305742 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67305806 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67305870 = INTEGER: 9488
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67305934 = INTEGER: 12344
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67305998 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306062 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306126 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306190 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306254 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306318 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306382 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306446 = INTEGER: 22768
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306510 = INTEGER: 21672
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306574 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306638 = INTEGER: 25050
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306702 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306766 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306830 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306894 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67306958 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7.67307022 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67125326 = INTEGER: 641
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67125390 = INTEGER: 618
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67125454 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67125518 = INTEGER: 1031
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67272782 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67305550 = INTEGER: 0
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67305614 = INTEGER: 0
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67305678 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67305742 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67305806 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67305870 = INTEGER: 303
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67305934 = INTEGER: 156
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67305998 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306062 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306126 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306190 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306254 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306318 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306382 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306446 = INTEGER: 253
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306510 = INTEGER: 394
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306574 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306638 = INTEGER: 284
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306702 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306766 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306830 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306894 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67306958 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.8.67307022 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67125326 = INTEGER: 570
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67125390 = INTEGER: 598
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67125454 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67125518 = INTEGER: 457
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67272782 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67305550 = INTEGER: 247
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67305614 = INTEGER: 275
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67305678 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67305742 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67305806 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67305870 = INTEGER: 275
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67305934 = INTEGER: 311
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67305998 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306062 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306126 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306190 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306254 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306318 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306382 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306446 = INTEGER: 262
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306510 = INTEGER: 260
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306574 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306638 = INTEGER: 248
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306702 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306766 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306830 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306894 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67306958 = INTEGER: -1
# .1.3.6.1.4.1.2011.5.25.31.1.1.3.1.9.67307022 = INTEGER: -1
#
# sample info
#
# [
#  [
#   ['67108867', 'Quidway S5700 Routing Switch'],
#   ['67108869', 'Board slot 0'],
#   ['67108873', 'MPU Board 0'],
#   ['67125260', 'Card slot 0/1'],
#   ['67125261', 'ES510X4SA Card 0/1'],
#   ['67125326', 'XGigabitEthernet0/1/1'],
#   ['67125390', 'XGigabitEthernet0/1/2'],
#   ['67125454', 'XGigabitEthernet0/1/3'],
#   ['67125518', 'XGigabitEthernet0/1/4'],
#   ['67141644', 'Card slot 0/2'],
#   ['67158028', 'Card slot 0/3'],
#   ['67174412', 'Card slot 0/4'],
#   ['67174413', 'POWER Card 0/4'],
#   ['67190796', 'Card slot 0/5'],
#   ['67190797', 'POWER Card 0/5'],
#   ['67207180', 'Card slot 0/6'],
#   ['67223564', 'Card slot 0/7'],
#   ['67239948', 'Card slot 0/8'],
#   ['67272782', 'MEth0/0/1'],
#   ['67305550', 'GigabitEthernet0/0/1'],
#   ['67305614', 'GigabitEthernet0/0/2'],
#   ['67305678', 'GigabitEthernet0/0/3'],
#   ['67305742', 'GigabitEthernet0/0/4'],
#   ['67305806', 'GigabitEthernet0/0/5'],
#   ['67305870', 'GigabitEthernet0/0/6'],
#   ['67305934', 'GigabitEthernet0/0/7'],
#   ['67305998', 'GigabitEthernet0/0/8'],
#   ['67306062', 'GigabitEthernet0/0/9'],
#   ['67306126', 'GigabitEthernet0/0/10'],
#   ['67306190', 'GigabitEthernet0/0/11'],
#   ['67306254', 'GigabitEthernet0/0/12'],
#   ['67306318', 'GigabitEthernet0/0/13'],
#   ['67306382', 'GigabitEthernet0/0/14'],
#   ['67306446', 'GigabitEthernet0/0/15'],
#   ['67306510', 'GigabitEthernet0/0/16'],
#   ['67306574', 'GigabitEthernet0/0/17'],
#   ['67306638', 'GigabitEthernet0/0/18'],
#   ['67306702', 'GigabitEthernet0/0/19'],
#   ['67306766', 'GigabitEthernet0/0/20'],
#   ['67306830', 'GigabitEthernet0/0/21'],
#   ['67306894', 'GigabitEthernet0/0/22'],
#   ['67306958', 'GigabitEthernet0/0/23'],
#   ['67307022', 'GigabitEthernet0/0/24'],
#   ['67371013', 'Board slot 1'],
#   ['67633157', 'Board slot 2'],
#   ['67895301', 'Board slot 3'],
#   ['68157445', 'Board slot 4'],
#   ['68419589', 'Board slot 5'],
#   ['68681733', 'Board slot 6'],
#   ['68943877', 'Board slot 7'],
#   ['69206021', 'Board slot 8']
#  ],
#  [
#   ['67125326', '63', '3339', '26912', '641', '570'],
#   ['67125390', '52', '3302', '34320', '618', '598'],
#   ['67125454', '-255', '-1', '-1', '-1', '-1'],
#   ['67125518', '50', '3302', '36480', '1031', '457'],
#   ['67272782', '-255', '-1', '-1', '-1', '-1'],
#   ['67305550', '55', '3263', '15672', '0', '247'],
#   ['67305614', '51', '3283', '12302', '0', '275'],
#   ['67305678', '-255', '-1', '-1', '-1', '-1'],
#   ['67305742', '-255', '-1', '-1', '-1', '-1'],
#   ['67305806', '-255', '-1', '-1', '-1', '-1'],
#   ['67305870', '49', '3275', '9488', '303', '275'],
#   ['67305934', '53', '3276', '12344', '156', '311'],
#   ['67305998', '-255', '-1', '-1', '-1', '-1'],
#   ['67306062', '-255', '-1', '-1', '-1', '-1'],
#   ['67306126', '-255', '-1', '-1', '-1', '-1'],
#   ['67306190', '-255', '-1', '-1', '-1', '-1'],
#   ['67306254', '-255', '-1', '-1', '-1', '-1'],
#   ['67306318', '-255', '-1', '-1', '-1', '-1'],
#   ['67306382', '-255', '-1', '-1', '-1', '-1'],
#   ['67306446', '65', '3211', '22768', '253', '262'],
#   ['67306510', '62', '3207', '21672', '394', '260'],
#   ['67306574', '-255', '-1', '-1', '-1', '-1'],
#   ['67306638', '51', '3280', '25050', '284', '248'],
#   ['67306702', '-255', '-1', '-1', '-1', '-1'],
#   ['67306766', '-255', '-1', '-1', '-1', '-1'],
#   ['67306830', '-255', '-1', '-1', '-1', '-1'],
#   ['67306894', '-255', '-1', '-1', '-1', '-1'],
#   ['67306958', '-255', '-1', '-1', '-1', '-1'],
#   ['67307022', '-255', '-1', '-1', '-1', '-1']
#  ]
# ]
#
# sample parse
#
# {
#  'XGigabitEthernet0/1/1': HuaweiEntityOptical(temperature=63.0, voltage=3.339, current=0.26912, rx_power=-6.41, tx_power=-5.7),
#  'XGigabitEthernet0/1/2': HuaweiEntityOptical(temperature=52.0, voltage=3.302, current=0.3432, rx_power=-6.18, tx_power=-5.98),
#  'XGigabitEthernet0/1/4': HuaweiEntityOptical(temperature=50.0, voltage=3.302, current=0.3648, rx_power=-10.31, tx_power=-4.57),
#  'GigabitEthernet0/0/1': HuaweiEntityOptical(temperature=55.0, voltage=3.263, current=0.15672, rx_power=0.0, tx_power=-2.47),
#  'GigabitEthernet0/0/2': HuaweiEntityOptical(temperature=51.0, voltage=3.283, current=0.12302, rx_power=0.0, tx_power=-2.75),
#  'GigabitEthernet0/0/6': HuaweiEntityOptical(temperature=49.0, voltage=3.275, current=0.09488, rx_power=-3.03, tx_power=-2.75),
#  'GigabitEthernet0/0/7': HuaweiEntityOptical(temperature=53.0, voltage=3.276, current=0.12344, rx_power=-1.56, tx_power=-3.11),
#  'GigabitEthernet0/0/15': HuaweiEntityOptical(temperature=65.0, voltage=3.211, current=0.22768, rx_power=-2.53, tx_power=-2.62),
#  'GigabitEthernet0/0/16': HuaweiEntityOptical(temperature=62.0, voltage=3.207, current=0.21672, rx_power=-3.94, tx_power=-2.6),
#  'GigabitEthernet0/0/18': HuaweiEntityOptical(temperature=51.0, voltage=3.28, current=0.2505, rx_power=-2.84, tx_power=-2.48)
# }
#

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from cmk.agent_based.v2 import (
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    OIDEnd,
    Result,
    SNMPSection,
    SNMPTree,
    Service,
    State,
    StringTable,
    check_levels,
    get_value_store,
    startswith,
)
try:
    from cmk.base.plugins.agent_based.utils.temperature import check_temperature  # CMK 2.3.x
except ModuleNotFoundError:
    from cmk.plugins.lib.temperature import check_temperature #  CMK 2.4.x

from cmk.rulesets.v1.form_specs import migrate_to_float_simple_levels


@dataclass
class HuaweiEntityOptical:
    temperature: float
    voltage: float
    current: float
    rx_power: float
    tx_power: float


def parse_huawei_entity_optical(string_table: Sequence[StringTable]) -> Mapping[str, HuaweiEntityOptical]:
    entities_info, values_info = string_table
    pyhs_entities = dict(entities_info)
    entities = {}

    for value_line in values_info:
        index, temperature, voltage, current, rx_power, tx_power = value_line
        entity_name = pyhs_entities.get(index)
        if entity_name:
            if temperature != '-255':
                try:
                    temperature_i = int(temperature)
                    voltage_i = int(voltage)
                    current_i = int(current)
                    rx_power_i = int(rx_power)
                    tx_power_i = int(tx_power)
                except ValueError:
                    continue

                # Huawei uses -255/-1 as invalid/no-reading markers on some models.
                if temperature_i in (-255, -1):
                    continue
                if voltage_i in (-255, -1):
                    continue
                if current_i in (-255, -1):
                    continue
                # -1 is a valid optical-power reading: -0.01 dBm.
                # Only -255 is treated as unavailable for RX/TX power.
                if rx_power_i == -255 or tx_power_i == -255:
                    continue

                # Do not discover sensors without any reading.
                if not any((temperature_i, voltage_i, current_i, rx_power_i, tx_power_i)):
                    continue

                # Old VRP models report optical power as positive magnitude, e.g. 330 -> -3.30 dBm.
                # S5755/YunShan reports it already signed, e.g. -226 -> -2.26 dBm.
                if rx_power_i > 0:
                    rx_power_i *= -1
                if tx_power_i > 0:
                    tx_power_i *= -1

                entities.update({entity_name: HuaweiEntityOptical(
                    temperature=float(temperature_i),
                    voltage=float(voltage_i) / 1000,  # is mVolts
                    current=float(current_i) / 100000,
                    rx_power=float(rx_power_i) / 100,
                    tx_power=float(tx_power_i) / 100
                )})

    return entities


snmp_section_huawei_entity_optical = SNMPSection(
    name='huawei_entity_optical',
    parse_function=parse_huawei_entity_optical,
    detect=startswith('.1.3.6.1.2.1.1.2.0', '.1.3.6.1.4.1.2011'),
    fetch=[
        SNMPTree(
            base='.1.3.6.1.2.1.47.1.1.1.1',  # entPhysicalEntry
            oids=[
                OIDEnd(),  # entPhysicalIndex
                '7',  # entPhysicalName
            ]
        ),
        SNMPTree(
            base='.1.3.6.1.4.1.2011.5.25.31.1.1.3.1',  # hwOpticalModuleInfoEntry
            oids=[
                OIDEnd(),  # index
                '5',  # hwEntityOpticalTemperature
                '6',  # hwEntityOpticalVoltage
                '7',  # hwEntityOpticalBiasCurrent
                '8',  # hwEntityOpticalRxPower
                '9',  # hwEntityOpticalTxPower
            ]
        )
    ]
)


def discovery_huawei_entity_optical_temp(section: Mapping[str, HuaweiEntityOptical]) -> DiscoveryResult:
    for key in section.keys():
        yield Service(item=key)


def check_huawei_entity_optical_temp(item, params, section: Mapping[str, HuaweiEntityOptical]) -> CheckResult:
    try:
        entity = section[item]
    except KeyError:
        yield Result(state=State.UNKNOWN, notice='Item not found in SNMP data')
        return

    value_store = get_value_store()

    yield from check_temperature(
        entity.temperature,
        params=params,
        unique_name='temp',
        value_store=value_store,
    )


check_plugin_huawei_entity_optical_temp = CheckPlugin(
    name='huawei_entity_optical_temp',
    service_name='Temperature %s',
    discovery_function=discovery_huawei_entity_optical_temp,
    sections=['huawei_entity_optical'],
    check_function=check_huawei_entity_optical_temp,
    check_default_parameters={},
    check_ruleset_name='temperature'
)


def discovery_huawei_entity_optical_current(section: Mapping[str, HuaweiEntityOptical]) -> DiscoveryResult:
    for key in section.keys():
        yield Service(item=key)


def check_huawei_entity_optical_current(item, params, section: Mapping[str, HuaweiEntityOptical]) -> CheckResult:
    try:
        entity = section[item]
    except KeyError:
        yield Result(state=State.UNKNOWN, notice='Item not found in SNMP data')
        return

    yield from check_levels(
        value=entity.current,
        levels_upper=migrate_to_float_simple_levels(params.get('levels_upper')),
        levels_lower=migrate_to_float_simple_levels(params.get('levels_lower')),
        label='Current',
        metric_name='current',
        render_func=lambda x: f'{x} Ampere'
    )


check_plugin_huawei_entity_optical_current = CheckPlugin(
    name='huawei_entity_optical_current',
    service_name='Current %s',
    discovery_function=discovery_huawei_entity_optical_current,
    sections=['huawei_entity_optical'],
    check_function=check_huawei_entity_optical_current,
    check_default_parameters={
        # 'levels_lower': (3.3, 3.5),
        # 'levels_upper': (3.3, 3.5),
    },
    check_ruleset_name='current_with_item'
)


def discovery_huawei_entity_optical_dom(section: Mapping[str, HuaweiEntityOptical]) -> DiscoveryResult:
    for key in section.keys():
        yield Service(
            item=key,
            parameters={
                'rx_power': section[key].rx_power,
                'tx_power': section[key].tx_power,
            }
        )


#
# Deviation extension is based on CheckMK PR #211 Add deviation power to cisco_temperature.dom by agabellini
#
def _check_deviation(
        value: float,
        first_value: float,
        levels_upper,
        label: str,
        metric: str
):
    levels_upper = migrate_to_float_simple_levels(levels_upper)
    if isinstance(levels_upper, tuple) and levels_upper[0] == 'fixed':
        levels_lower = ('fixed', tuple([x * -1 for x in levels_upper[1]]))
    else:
        levels_lower = None

    deviation = value - first_value
    return check_levels(
        value=deviation,
        label=label,
        metric_name=metric,
        levels_upper=levels_upper,
        levels_lower=levels_lower,
        render_func=lambda x: f'{x} dBm',
        notice_only=True,
    )


def check_huawei_entity_optical_dom(item, params, section: Mapping[str, HuaweiEntityOptical]) -> CheckResult:
    try:
        entity = section[item]
    except KeyError:
        yield Result(state=State.UNKNOWN, notice='Item not found in SNMP data')
        return

    yield from check_levels(
        value=entity.tx_power,
        label='TX Signal power',
        levels_upper=migrate_to_float_simple_levels(params.get('tx_upper_levels')),
        levels_lower=migrate_to_float_simple_levels(params.get('tx_lower_levels')),
        metric_name='tx_light',
        render_func=lambda x: f'{x} dBm',
    )

    yield from check_levels(
        value=entity.rx_power,
        label='RX Signal power',
        levels_upper=migrate_to_float_simple_levels(params.get('rx_upper_levels')),
        levels_lower=migrate_to_float_simple_levels(params.get('rx_lower_levels')),
        metric_name='rx_light',
        render_func=lambda x: f'{x} dBm'
    )

    yield from _check_deviation(
        value=entity.tx_power,
        first_value=params.get('tx_power'),
        levels_upper=params.get('deviation_levels'),
        label='TX Deviation',
        metric='tx_deviation_dbm'
    )

    yield from _check_deviation(
        value=entity.rx_power,
        first_value=params.get('rx_power'),
        levels_upper=params.get('deviation_levels'),
        label='RX Deviation',
        metric='rx_deviation_dbm'
    )


check_plugin_huawei_entity_optical_dom = CheckPlugin(
    name='huawei_entity_optical_dom',
    service_name='Dom %s',
    discovery_function=discovery_huawei_entity_optical_dom,
    sections=['huawei_entity_optical'],
    check_function=check_huawei_entity_optical_dom,
    check_default_parameters={
        # 'tx_lower_levels': (3.3, 3.5),
        # 'tx_upper_levels': (3.3, 3.5),
        # 'rx_lower_levels': (3.3, 3.5),
        # 'rx_upper_levels': (3.3, 3.5),
        # 'deviation_levels': (1.0, 2.0),
    },
    check_ruleset_name='dom'
)


def discovery_huawei_entity_optical_voltage(section: Mapping[str, HuaweiEntityOptical]) -> DiscoveryResult:
    for key in section.keys():
        yield Service(item=key)


def check_huawei_entity_optical_voltage(item, params, section: Mapping[str, HuaweiEntityOptical]) -> CheckResult:
    try:
        entity = section[item]
    except KeyError:
        yield Result(state=State.UNKNOWN, notice='Item not found in SNMP data')
        return

    yield from check_levels(
        value=entity.voltage,
        levels_upper=migrate_to_float_simple_levels(params.get('levels_upper')),
        levels_lower=migrate_to_float_simple_levels(params.get('levels_lower')),
        label='Voltage',
        metric_name='voltage',
        render_func=lambda x: f'{x} Volt'
    )


check_plugin_huawei_entity_optical_voltage = CheckPlugin(
    name='huawei_entity_optical_voltage',
    service_name='Voltage %s',
    discovery_function=discovery_huawei_entity_optical_voltage,
    sections=['huawei_entity_optical'],
    check_function=check_huawei_entity_optical_voltage,
    check_default_parameters={
        # 'levels_lower': (3.3, 3.5),
        # 'levels_upper': (3.3, 3.5),
    },
    check_ruleset_name='voltage'
)

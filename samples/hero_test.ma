//Maya ASCII 2024 scene
//Name: hero_test.ma
//Last modified: Thu, Nov 26, 2026 05:41:00 PM
//Codeset: 1252
requires maya "2024";
currentUnit -l centimeter -a degree -t film;
fileInfo "application" "maya";
fileInfo "product" "Maya 2024";
fileInfo "version" "2024";
fileInfo "cutIdentifier" "202310181224-69282f2959";
fileInfo "osv" "Windows 11 Pro for Workstations v2009 (Build: 26300)";
fileInfo "UUID" "257698C6-4C7D-BBCB-B7C8-608517D50F43";
createNode transform -s -n "persp";
	rename -uid "A6F658CE-4C43-29CD-DB0D-19B796A0769B";
	setAttr ".v" no;
	setAttr ".t" -type "double3" 28 21 28 ;
	setAttr ".r" -type "double3" -27.938352729602379 44.999999999999972 -5.172681101354183e-14 ;
createNode camera -s -n "perspShape" -p "persp";
	rename -uid "A2D7C190-4A73-9BE2-C5FB-44A7C6B900CC";
	setAttr -k off ".v" no;
	setAttr ".fl" 34.999999999999993;
	setAttr ".coi" 44.82186966202994;
	setAttr ".imn" -type "string" "persp";
	setAttr ".den" -type "string" "persp_depth";
	setAttr ".man" -type "string" "persp_mask";
	setAttr ".hc" -type "string" "viewSet -p %camera";
createNode transform -s -n "top";
	rename -uid "A1B2E485-4704-2480-1A0A-3CBFE1DD1258";
	setAttr ".v" no;
	setAttr ".t" -type "double3" 0 1000.1 0 ;
	setAttr ".r" -type "double3" -90 0 0 ;
createNode camera -s -n "topShape" -p "top";
	rename -uid "C3DCD75E-41B8-A250-EE9D-AD828D4A64DB";
	setAttr -k off ".v" no;
	setAttr ".rnd" no;
	setAttr ".coi" 1000.1;
	setAttr ".ow" 30;
	setAttr ".imn" -type "string" "top";
	setAttr ".den" -type "string" "top_depth";
	setAttr ".man" -type "string" "top_mask";
	setAttr ".hc" -type "string" "viewSet -t %camera";
	setAttr ".o" yes;
createNode transform -s -n "front";
	rename -uid "A6C8F337-4061-D4C9-10BD-558D19D22A0A";
	setAttr ".v" no;
	setAttr ".t" -type "double3" 0 0 1000.1 ;
createNode camera -s -n "frontShape" -p "front";
	rename -uid "097CDFF5-45F8-F530-F1E0-1885390DEF18";
	setAttr -k off ".v" no;
	setAttr ".rnd" no;
	setAttr ".coi" 1000.1;
	setAttr ".ow" 30;
	setAttr ".imn" -type "string" "front";
	setAttr ".den" -type "string" "front_depth";
	setAttr ".man" -type "string" "front_mask";
	setAttr ".hc" -type "string" "viewSet -f %camera";
	setAttr ".o" yes;
createNode transform -s -n "side";
	rename -uid "7143156D-4F10-5D92-C9F7-7C87D8B22307";
	setAttr ".v" no;
	setAttr ".t" -type "double3" 1000.1 0 0 ;
	setAttr ".r" -type "double3" 0 90 0 ;
createNode camera -s -n "sideShape" -p "side";
	rename -uid "C8A17455-476E-254F-B7FF-149BE1A416F5";
	setAttr -k off ".v" no;
	setAttr ".rnd" no;
	setAttr ".coi" 1000.1;
	setAttr ".ow" 30;
	setAttr ".imn" -type "string" "side";
	setAttr ".den" -type "string" "side_depth";
	setAttr ".man" -type "string" "side_mask";
	setAttr ".hc" -type "string" "viewSet -s %camera";
	setAttr ".o" yes;
createNode transform -n "hero_rig";
	rename -uid "250D6BC9-4829-36D2-86A3-B98BEDFB0F54";
createNode transform -n "skeleton" -p "hero_rig";
	rename -uid "60B54F44-4557-1941-0FF6-2898BD2C8889";
createNode joint -n "root_jnt" -p "skeleton";
	rename -uid "E68F29A4-4771-1217-F463-808D2E4B47FA";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" 90 -8.5307656099481406 90 ;
	setAttr ".bps" -type "matrix" 0 0.98893635286829751 0.14834045293024478 0 0 -0.14834045293024478 0.98893635286829751 0
		 1 0 0 0 0 10 0 1;
createNode joint -n "spine1_jnt" -p "root_jnt";
	rename -uid "CAE4CF1E-4279-AF60-2AB8-409ECB55CE52";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".t" -type "double3" 2.0223748416156684 -3.3306690738754696e-16 3.6977854932234928e-32 ;
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" 0 0 -11.393170836059873 ;
	setAttr ".bps" -type "matrix" 0 0.99875233887784476 -0.04993761694389201 0 0 0.04993761694389201 0.99875233887784476 0
		 1 0 0 0 3.6977854932234928e-32 12 0.29999999999999999 1;
createNode joint -n "spine2_jnt" -p "spine1_jnt";
	rename -uid "1B48439F-4262-A074-09BF-E489F57A1E4B";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".t" -type "double3" 2.0024984394500791 -6.3837823915946501e-16 7.3955709864469854e-33 ;
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" 0 0 -2.8481879113879942 ;
	setAttr ".bps" -type "matrix" 0 0.99503719020998915 -0.099503719021000428 0 0 0.099503719021000428 0.99503719020998915 0
		 1 0 0 0 4.4373425918681915e-32 14 0.19999999999999979 1;
createNode joint -n "neck_jnt" -p "spine2_jnt";
	rename -uid "9DB6DCAE-418F-A08E-177C-4DA765919E2A";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".t" -type "double3" 2.0099751242241779 2.6645352591003757e-15 -6.23116081181541e-33 ;
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" -84.289406862500286 -90 0 ;
	setAttr ".bps" -type "matrix" 1 0 0 0 0 1.0000000000000002 -2.3592239273284576e-16 0
		 0 2.3592239273284576e-16 1.0000000000000002 0 3.8142265106866508e-32 16 -5.8286708792820718e-16 1;
createNode aimConstraint -n "neck_jnt_aimConstraint1" -p "neck_jnt";
	rename -uid "217F92E2-4BFB-2E73-4EEC-658B4C0D4FF0";
	addAttr -dcb 0 -ci true -sn "w0" -ln "look_ctrlW0" -dv 1 -at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr ".wut" 2;
	setAttr ".o" -type "double3" 0 90 0 ;
	setAttr -k on ".w0";
createNode joint -n "L_shoulder_jnt" -p "spine2_jnt";
	rename -uid "1944766E-4E21-AFA7-3172-B9BE17CE9F45";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" -1.0541511750140388e-12 -78.690067525979785 -84.289406862499249 ;
createNode joint -n "L_elbow_jnt" -p "L_shoulder_jnt";
	rename -uid "98939391-4BE7-5411-CA3E-D8BAF8E6F7B0";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".t" -type "double3" 2.5495097567963936 -1.3699599258129394e-15 8.3266726846886741e-16 ;
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" 0 -22.619864948040419 0 ;
createNode joint -n "L_wrist_jnt" -p "L_elbow_jnt";
	rename -uid "A2C41D67-46E6-F173-66D0-72B21A6BAC74";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".t" -type "double3" 2.5495097567963918 6.8695049648681502e-16 1.6653345369377348e-16 ;
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" 101.36487696703371 5.5993393365216848 91.123518657700629 ;
createNode orientConstraint -n "L_wrist_jnt_orientConstraint1" -p "L_wrist_jnt";
	rename -uid "4FE9BB58-4156-7C37-8BB0-10BDA5F73204";
	addAttr -dcb 0 -ci true -k true -sn "w0" -ln "L_wrist_ctrlW0" -dv 1 -min 0 -at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr ".lr" -type "double3" 1.9083328088781157e-14 -6.3611093629268616e-15 -1.0304997167941794e-12 ;
	setAttr ".rsrr" -type "double3" 1.9083328088781157e-14 -6.3611093629268616e-15 -1.0304997167941794e-12 ;
	setAttr -k on ".w0";
createNode orientConstraint -n "L_elbow_jnt_orientConstraint1" -p "L_elbow_jnt";
	rename -uid "456E94C1-4C62-5347-BCEA-F19EFABA98DC";
	addAttr -dcb 0 -ci true -k true -sn "w0" -ln "L_elbow_ctrlW0" -dv 1 -min 0 -at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr ".lr" -type "double3" 0 6.3611093629270335e-15 0 ;
	setAttr ".rsrr" -type "double3" 0 6.3611093629270335e-15 0 ;
	setAttr -k on ".w0";
createNode parentConstraint -n "L_shoulder_jnt_parentConstraint1" -p "L_shoulder_jnt";
	rename -uid "0D6E7976-4124-1C32-33B1-D7B2D95B2B4C";
	addAttr -dcb 0 -ci true -k true -sn "w0" -ln "L_shoulder_ctrlW0" -dv 1 -min 0 -at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr ".tg[0].tot" -type "double3" -2.2204460492503131e-16 1.7763568394002505e-15 
		-2.7755575615628914e-16 ;
	setAttr ".tg[0].tor" -type "double3" 1.0090309726943004e-12 4.7708320221952759e-15 
		1.914678627112761e-13 ;
	setAttr ".lr" -type "double3" -1.0177774980683256e-12 -3.1805546814653536e-15 -2.0673605429512859e-13 ;
	setAttr ".rst" -type "double3" 1.512456529119186 -0.049751859510496876 1.4999999999999998 ;
	setAttr ".rsrr" -type "double3" -1.0177774980683256e-12 -3.1805546814653536e-15 
		-2.0673605429512859e-13 ;
	setAttr -k on ".w0";
createNode orientConstraint -n "spine2_jnt_orientConstraint1" -p "spine2_jnt";
	rename -uid "65D73FD4-4A69-534F-37B7-078526045ADC";
	addAttr -dcb 0 -ci true -k true -sn "w0" -ln "spine2_ctrlW0" -dv 1 -min 0 -at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr ".lr" -type "double3" -84.289406862500272 -90 0 ;
	setAttr ".o" -type "double3" 90 5.7105931374997452 90 ;
	setAttr ".rsrr" -type "double3" 0 0 -6.3611093629270304e-15 ;
	setAttr -k on ".w0";
createNode orientConstraint -n "spine1_jnt_orientConstraint1" -p "spine1_jnt";
	rename -uid "F91CA880-4F5D-3502-76B4-04A07288D55D";
	addAttr -dcb 0 -ci true -k true -sn "w0" -ln "spine1_ctrlW0" -dv 1 -min 0 -at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr ".lr" -type "double3" -87.137594773888267 -90 0 ;
	setAttr ".o" -type "double3" 90 2.8624052261117514 90 ;
	setAttr -k on ".w0";
createNode joint -n "L_hip_jnt" -p "root_jnt";
	rename -uid "B2444B3A-4C50-939B-29BD-86822373C21E";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".t" -type "double3" -0.49446817643414853 0.07417022646512228 1 ;
	setAttr ".r" -type "double3" -1.3910316055374092e-14 -5.1624564629573169e-31 1.8547088073832213e-15 ;
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" 90 3.1805546814635183e-15 163.87459102146042 ;
createNode joint -n "L_knee_jnt" -p "L_hip_jnt";
	rename -uid "67888FFF-42DA-B041-E4FA-5C93A980B779";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".t" -type "double3" 4.539823785126468 1.3439013785139695e-32 -4.4408920985006262e-16 ;
	setAttr ".r" -type "double3" -8.0796411384943921e-30 7.2774937641221361e-14 2.7946052879027689e-29 ;
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" 0 16.125408978539578 0 ;
createNode joint -n "L_ankle_jnt" -p "L_knee_jnt";
	rename -uid "AA189B9B-4C13-B241-95D7-0AAB9503240A";
	addAttr -ci true -sn "liw" -ln "lockInfluenceWeights" -min 0 -max 1 -at "bool";
	setAttr ".t" -type "double3" 4.0447496832313359 4.4905742271687375e-16 -3.4300333312116924e-16 ;
	setAttr ".mnrl" -type "double3" -360 -360 -360 ;
	setAttr ".mxrl" -type "double3" 360 360 360 ;
	setAttr ".jo" -type "double3" 90 0 -180 ;
createNode ikEffector -n "effector1" -p "L_knee_jnt";
	rename -uid "706EE6F3-4CD6-7FA8-98D9-DCB01AAA6D0D";
	setAttr ".v" no;
	setAttr ".hd" yes;
createNode parentConstraint -n "root_jnt_parentConstraint1" -p "root_jnt";
	rename -uid "5A4509CC-4918-1BFB-3F1F-6FA647BCEFE4";
	addAttr -dcb 0 -ci true -k true -sn "w0" -ln "cog_ctrlW0" -dv 1 -min 0 -at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr ".tg[0].tor" -type "double3" 90 -8.5307656099481406 90 ;
	setAttr ".rst" -type "double3" 0 10 0 ;
	setAttr -k on ".w0";
createNode transform -n "controls" -p "hero_rig";
	rename -uid "4D98BF66-4E70-BA24-725D-FE9DAE4F2383";
createNode transform -n "main_ctrl_grp" -p "controls";
	rename -uid "2C3D3A61-456E-BE77-3876-F997CB9F7412";
createNode transform -n "main_ctrl" -p "main_ctrl_grp";
	rename -uid "95530322-4319-C5A3-44A3-C5B7911F09FF";
createNode nurbsCurve -n "main_ctrlShape" -p "main_ctrl";
	rename -uid "D5378931-40CF-312B-F3F0-05BC6598594C";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 22;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		4.7016697493473467 2.878942404593084e-16 -4.7016697493473476
		4.0714393938665476e-16 4.0714393938665476e-16 -6.6491651253263262
		-4.7016697493473467 2.8789424045930825e-16 -4.7016697493473458
		-6.6491651253263289 2.1106413714036163e-32 -3.446938942514898e-16
		-4.7016697493473467 -2.8789424045930835e-16 4.7016697493473467
		-6.6605141817619351e-16 -4.07143939386655e-16 6.6491651253263306
		4.7016697493473467 -2.8789424045930825e-16 4.7016697493473458
		6.6491651253263289 -5.5522075260660602e-32 9.067443004679754e-16
		4.7016697493473467 2.878942404593084e-16 -4.7016697493473476
		4.0714393938665476e-16 4.0714393938665476e-16 -6.6491651253263262
		-4.7016697493473467 2.8789424045930825e-16 -4.7016697493473458
		;
createNode transform -n "cog_ctrl_grp" -p "main_ctrl";
	rename -uid "440CC999-4C2A-6894-009A-FC976F96DD3E";
	setAttr ".t" -type "double3" 0 10 0 ;
createNode transform -n "cog_ctrl" -p "cog_ctrl_grp";
	rename -uid "890B1BD8-4EDD-42A9-45D8-C6AF86AE033A";
	setAttr ".ro" 2;
createNode nurbsCurve -n "cog_ctrlShape" -p "cog_ctrl";
	rename -uid "B8D6030B-4F26-5FAB-FBE2-868E16CA1599";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 17;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		2.3508348746736734 1.439471202296542e-16 -2.3508348746736738
		2.0357196969332738e-16 2.0357196969332738e-16 -3.3245825626631631
		-2.3508348746736734 1.4394712022965413e-16 -2.3508348746736729
		-3.3245825626631644 1.0553206857018082e-32 -1.723469471257449e-16
		-2.3508348746736734 -1.4394712022965418e-16 2.3508348746736734
		-3.3302570908809675e-16 -2.035719696933275e-16 3.3245825626631653
		2.3508348746736734 -1.4394712022965413e-16 2.3508348746736729
		3.3245825626631644 -2.7761037630330301e-32 4.533721502339877e-16
		2.3508348746736734 1.439471202296542e-16 -2.3508348746736738
		2.0357196969332738e-16 2.0357196969332738e-16 -3.3245825626631631
		-2.3508348746736734 1.4394712022965413e-16 -2.3508348746736729
		;
createNode transform -n "spine1_ctrl_grp" -p "cog_ctrl";
	rename -uid "1A762ACB-4D2F-F71D-081C-3EAFACAC878B";
	setAttr ".t" -type "double3" 0 2 0.3 ;
createNode transform -n "spine1_ctrl" -p "spine1_ctrl_grp";
	rename -uid "B6844199-4F25-88E0-470E-599370E75711";
createNode nurbsCurve -n "spine1_ctrlShape" -p "spine1_ctrl";
	rename -uid "F808BCBF-4B17-8E82-4B8C-47BA016492E2";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 18;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		1.723945574760694 1.0556122150174642e-16 -1.7239455747606942
		1.4928611110844009e-16 1.4928611110844009e-16 -2.4380272126196529
		-1.723945574760694 1.0556122150174638e-16 -1.7239455747606938
		-2.4380272126196543 7.7390183618132603e-33 -1.2638776122554628e-16
		-1.723945574760694 -1.0556122150174641e-16 1.723945574760694
		-2.4421885333127097e-16 -1.4928611110844018e-16 2.4380272126196547
		1.723945574760694 -1.0556122150174638e-16 1.7239455747606938
		2.4380272126196543 -2.0358094262242222e-32 3.3247291017159103e-16
		1.723945574760694 1.0556122150174642e-16 -1.7239455747606942
		1.4928611110844009e-16 1.4928611110844009e-16 -2.4380272126196529
		-1.723945574760694 1.0556122150174638e-16 -1.7239455747606938
		;
createNode transform -n "spine2_ctrl_grp" -p "spine1_ctrl";
	rename -uid "0ECFCFBB-4170-5992-5EF2-A4825AD1172D";
	setAttr ".t" -type "double3" 0 2 -0.099999999999999978 ;
createNode transform -n "spine2_ctrl" -p "spine2_ctrl_grp";
	rename -uid "8824AD03-46C7-913E-1089-82A9217C47B8";
	setAttr ".ro" 4;
createNode nurbsCurve -n "spine2_ctrlShape" -p "spine2_ctrl";
	rename -uid "4BA9A211-4244-A974-435E-F7843A8F01BF";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 18;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		1.723945574760694 1.0556122150174642e-16 -1.7239455747606942
		1.4928611110844009e-16 1.4928611110844009e-16 -2.4380272126196529
		-1.723945574760694 1.0556122150174638e-16 -1.7239455747606938
		-2.4380272126196543 7.7390183618132603e-33 -1.2638776122554628e-16
		-1.723945574760694 -1.0556122150174641e-16 1.723945574760694
		-2.4421885333127097e-16 -1.4928611110844018e-16 2.4380272126196547
		1.723945574760694 -1.0556122150174638e-16 1.7239455747606938
		2.4380272126196543 -2.0358094262242222e-32 3.3247291017159103e-16
		1.723945574760694 1.0556122150174642e-16 -1.7239455747606942
		1.4928611110844009e-16 1.4928611110844009e-16 -2.4380272126196529
		-1.723945574760694 1.0556122150174638e-16 -1.7239455747606938
		;
createNode transform -n "L_shoulder_ctrl_grp" -p "spine2_ctrl";
	rename -uid "39665154-4915-6937-FF79-C7934CF70FD8";
	setAttr ".t" -type "double3" 1.5 1.5 -0.2 ;
	setAttr ".r" -type "double3" 1.0531126119995774e-12 11.309932474020226 2.0975029891143972e-13 ;
createNode transform -n "L_shoulder_ctrl" -p "L_shoulder_ctrl_grp";
	rename -uid "A1241205-4A10-4F97-0510-FBBA2DDD4A4F";
createNode nurbsCurve -n "L_shoulder_ctrlShape" -p "L_shoulder_ctrl";
	rename -uid "78DEBEFC-47A9-7B5C-CCA9-839DB0FCC2A3";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 6;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		4.7982373409884725e-17 0.7836116248912246 -0.78361162489122449
		4.1550626846842558e-33 1.1081941875543877 -6.7857323231109122e-17
		-4.7982373409884725e-17 0.78361162489122438 0.78361162489122449
		-6.7857323231109146e-17 5.7448982375248304e-17 1.1081941875543881
		-4.7982373409884725e-17 -0.78361162489122449 0.78361162489122449
		-6.7973144778085889e-33 -1.1081941875543884 1.1100856969603225e-16
		4.7982373409884725e-17 -0.78361162489122438 -0.78361162489122449
		6.7857323231109146e-17 -1.511240500779959e-16 -1.1081941875543881
		4.7982373409884725e-17 0.7836116248912246 -0.78361162489122449
		4.1550626846842558e-33 1.1081941875543877 -6.7857323231109122e-17
		-4.7982373409884725e-17 0.78361162489122438 0.78361162489122449
		;
createNode transform -n "L_elbow_ctrl_grp" -p "L_shoulder_ctrl";
	rename -uid "ACC75523-4C4C-4E29-20F2-E68856DB20F0";
	setAttr ".t" -type "double3" 2.5495097567963927 0 5.5511151231257827e-16 ;
	setAttr ".r" -type "double3" 0 -22.619864948040423 0 ;
createNode transform -n "L_elbow_ctrl" -p "L_elbow_ctrl_grp";
	rename -uid "E92F32B0-4CC3-41AD-0C53-DB832278BF6E";
createNode nurbsCurve -n "L_elbow_ctrlShape" -p "L_elbow_ctrl";
	rename -uid "C803481D-43CC-EDE5-81C6-1B909DCAD48F";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 6;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		4.7982373409884725e-17 0.7836116248912246 -0.78361162489122449
		4.1550626846842558e-33 1.1081941875543877 -6.7857323231109122e-17
		-4.7982373409884725e-17 0.78361162489122438 0.78361162489122449
		-6.7857323231109146e-17 5.7448982375248304e-17 1.1081941875543881
		-4.7982373409884725e-17 -0.78361162489122449 0.78361162489122449
		-6.7973144778085889e-33 -1.1081941875543884 1.1100856969603225e-16
		4.7982373409884725e-17 -0.78361162489122438 -0.78361162489122449
		6.7857323231109146e-17 -1.511240500779959e-16 -1.1081941875543881
		4.7982373409884725e-17 0.7836116248912246 -0.78361162489122449
		4.1550626846842558e-33 1.1081941875543877 -6.7857323231109122e-17
		-4.7982373409884725e-17 0.78361162489122438 0.78361162489122449
		;
createNode transform -n "L_wrist_ctrl_grp" -p "L_elbow_ctrl";
	rename -uid "853CBBA3-4594-6E82-5D72-A5B86152488B";
	setAttr ".t" -type "double3" 2.5495097567963918 1.7763568394002505e-15 1.1102230246251565e-15 ;
	setAttr ".r" -type "double3" 101.36487696703371 5.5993393365216848 91.123518657700629 ;
createNode transform -n "L_wrist_ctrl" -p "L_wrist_ctrl_grp";
	rename -uid "B167BC63-4D13-443A-E2F6-3FB70B1BDFB0";
createNode nurbsCurve -n "L_wrist_ctrlShape" -p "L_wrist_ctrl";
	rename -uid "8F03A24F-4978-C452-7865-3CAB06C12D8B";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 6;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		4.7982373409884725e-17 0.7836116248912246 -0.78361162489122449
		4.1550626846842558e-33 1.1081941875543877 -6.7857323231109122e-17
		-4.7982373409884725e-17 0.78361162489122438 0.78361162489122449
		-6.7857323231109146e-17 5.7448982375248304e-17 1.1081941875543881
		-4.7982373409884725e-17 -0.78361162489122449 0.78361162489122449
		-6.7973144778085889e-33 -1.1081941875543884 1.1100856969603225e-16
		4.7982373409884725e-17 -0.78361162489122438 -0.78361162489122449
		6.7857323231109146e-17 -1.511240500779959e-16 -1.1081941875543881
		4.7982373409884725e-17 0.7836116248912246 -0.78361162489122449
		4.1550626846842558e-33 1.1081941875543877 -6.7857323231109122e-17
		-4.7982373409884725e-17 0.78361162489122438 0.78361162489122449
		;
createNode transform -n "head_ctrl_grp" -p "spine2_ctrl";
	rename -uid "3EA36063-417D-F1A5-3A90-8F937EC692A7";
	setAttr ".t" -type "double3" 0 2 -0.2 ;
createNode transform -n "head_ctrl" -p "head_ctrl_grp";
	rename -uid "82AC9202-4328-6681-B008-39857DC11D32";
	addAttr -ci true -k true -sn "squash" -ln "squash" -min -1 -max 1 -at "double";
	setAttr -k on ".squash";
createNode nurbsCurve -n "head_ctrlShape" -p "head_ctrl";
	rename -uid "83C3B181-4B37-A5CA-A49D-4D80074A0592";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 17;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		1.1754174373368367 7.19735601148271e-17 -1.1754174373368369
		1.0178598484666369e-16 1.0178598484666369e-16 -1.6622912813315815
		-1.1754174373368367 7.1973560114827063e-17 -1.1754174373368365
		-1.6622912813315822 5.2766034285090408e-33 -8.617347356287245e-17
		-1.1754174373368367 -7.1973560114827088e-17 1.1754174373368367
		-1.6651285454404838e-16 -1.0178598484666375e-16 1.6622912813315827
		1.1754174373368367 -7.1973560114827063e-17 1.1754174373368365
		1.6622912813315822 -1.388051881516515e-32 2.2668607511699385e-16
		1.1754174373368367 7.19735601148271e-17 -1.1754174373368369
		1.0178598484666369e-16 1.0178598484666369e-16 -1.6622912813315815
		-1.1754174373368367 7.1973560114827063e-17 -1.1754174373368365
		;
createNode transform -n "L_knee_pole_ctrl_grp" -p "main_ctrl";
	rename -uid "E6B0BF19-4E2E-ACB4-585C-79B95D55070B";
	setAttr ".t" -type "double3" 1 5 6 ;
createNode transform -n "L_knee_pole_ctrl" -p "L_knee_pole_ctrl_grp";
	rename -uid "D3DDE5F9-4094-4B1E-26B5-72BF8C9D8F7C";
createNode nurbsCurve -n "L_knee_pole_ctrlShape" -p "L_knee_pole_ctrl";
	rename -uid "A6474708-412C-11DA-5A01-BEBE9999FAA1";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 13;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		0.39180581244561224 2.3991186704942366e-17 -0.3918058124456123
		3.3928661615554561e-17 3.3928661615554561e-17 -0.55409709377719385
		-0.39180581244561224 2.399118670494236e-17 -0.39180581244561219
		-0.55409709377719407 1.7588678095030136e-33 -2.8724491187624152e-17
		-0.39180581244561224 -2.3991186704942363e-17 0.39180581244561224
		-5.5504284848016124e-17 -3.3928661615554586e-17 0.55409709377719418
		0.39180581244561224 -2.399118670494236e-17 0.39180581244561219
		0.55409709377719407 -4.6268396050550495e-33 7.556202503899795e-17
		0.39180581244561224 2.3991186704942366e-17 -0.3918058124456123
		3.3928661615554561e-17 3.3928661615554561e-17 -0.55409709377719385
		-0.39180581244561224 2.399118670494236e-17 -0.39180581244561219
		;
createNode transform -n "look_ctrl_grp" -p "main_ctrl";
	rename -uid "F47DC8A3-4C1E-82B3-FC94-04B33A177E86";
	setAttr ".t" -type "double3" 0 16 10 ;
createNode transform -n "look_ctrl" -p "look_ctrl_grp";
	rename -uid "95F9698D-4E35-A85F-573A-8299571F25A1";
createNode nurbsCurve -n "look_ctrlShape" -p "look_ctrl";
	rename -uid "2B714030-47CC-BAA6-3927-7588877DC770";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 9;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		0.47016697493473469 0.47016697493473475 0
		4.0714393938665469e-17 0.66491651253263262 0
		-0.47016697493473469 0.47016697493473458 0
		-0.66491651253263284 3.446938942514898e-17 0
		-0.47016697493473469 -0.47016697493473469 0
		-6.6605141817619341e-17 -0.66491651253263295 0
		0.47016697493473469 -0.47016697493473458 0
		0.66491651253263284 -9.067443004679754e-17 0
		0.47016697493473469 0.47016697493473475 0
		4.0714393938665469e-17 0.66491651253263262 0
		-0.47016697493473469 0.47016697493473458 0
		;
createNode transform -n "L_foot_ctrl_grp" -p "controls";
	rename -uid "1803DDEB-4AC8-F957-846E-0BAFF2B2544E";
createNode transform -n "L_foot_ctrl" -p "L_foot_ctrl_grp";
	rename -uid "C8199CAD-4C27-0670-FE50-1A82DBA13DF4";
	addAttr -ci true -k true -sn "space" -ln "space" -min 0 -max 1 -at "double";
	addAttr -ci true -k true -sn "kneeTwist" -ln "kneeTwist" -at "double";
	setAttr -k on ".space";
	setAttr -k on ".kneeTwist";
createNode nurbsCurve -n "L_foot_ctrlShape" -p "L_foot_ctrl";
	rename -uid "336491CF-4A38-0364-1E63-D9AF106E380A";
	setAttr -k off ".v";
	setAttr ".ove" yes;
	setAttr ".ovc" 13;
	setAttr ".cc" -type "nurbsCurve" 
		3 8 2 no 3
		13 -2 -1 0 1 2 3 4 5 6 7 8 9 10
		11
		0.94033394986946939 5.757884809186168e-17 -0.9403339498694695
		8.1428787877330939e-17 8.1428787877330951e-17 -1.3298330250652652
		-0.94033394986946939 5.7578848091861655e-17 -0.94033394986946917
		-1.3298330250652657 4.2212827428072325e-33 -6.893877885029796e-17
		-0.94033394986946939 -5.7578848091861668e-17 0.94033394986946939
		-1.3321028363523868e-16 -8.1428787877330988e-17 1.3298330250652659
		0.94033394986946939 -5.7578848091861655e-17 0.94033394986946917
		1.3298330250652657 -1.1104415052132119e-32 1.8134886009359508e-16
		0.94033394986946939 5.757884809186168e-17 -0.9403339498694695
		8.1428787877330939e-17 8.1428787877330951e-17 -1.3298330250652652
		-0.94033394986946939 5.7578848091861655e-17 -0.94033394986946917
		;
createNode ikHandle -n "L_leg_ikh" -p "L_foot_ctrl";
	rename -uid "CBF98AC3-4C47-5504-BF92-3187C5AF8D71";
	setAttr ".t" -type "double3" 4.4408920985006262e-16 4.4408920985006262e-16 -1.1102230246251565e-16 ;
	setAttr ".roc" yes;
createNode poleVectorConstraint -n "L_leg_ikh_poleVectorConstraint1" -p "L_leg_ikh";
	rename -uid "A454D2F1-4012-4374-3B2E-CFA5F48BED37";
	addAttr -dcb 0 -ci true -k true -sn "w0" -ln "L_knee_pole_ctrlW0" -dv 1 -min 0 
		-at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr ".rst" -type "double3" 0 -4.5 6 ;
	setAttr -k on ".w0";
createNode parentConstraint -n "L_foot_ctrl_grp_parentConstraint1" -p "L_foot_ctrl_grp";
	rename -uid "EC45B12E-430D-A811-A0F7-25AFFF4146B9";
	addAttr -dcb 0 -ci true -k true -sn "w0" -ln "main_ctrlW0" -dv 1 -min 0 -at "double";
	addAttr -dcb 0 -ci true -k true -sn "w1" -ln "cog_ctrlW1" -dv 1 -min 0 -at "double";
	setAttr -k on ".nds";
	setAttr -k off ".v";
	setAttr -k off ".tx";
	setAttr -k off ".ty";
	setAttr -k off ".tz";
	setAttr -k off ".rx";
	setAttr -k off ".ry";
	setAttr -k off ".rz";
	setAttr -k off ".sx";
	setAttr -k off ".sy";
	setAttr -k off ".sz";
	setAttr ".erp" yes;
	setAttr -s 2 ".tg";
	setAttr ".tg[0].tot" -type "double3" 1 1 0 ;
	setAttr ".tg[1].tot" -type "double3" 1 -9 0 ;
	setAttr ".rst" -type "double3" 1 1 0 ;
	setAttr -k on ".w0";
	setAttr -k on ".w1";
createNode transform -n "geo" -p "hero_rig";
	rename -uid "CA41A572-4015-7316-5B85-9FAD57A4D9D9";
	setAttr ".rp" -type "double3" 2.7749999761581421 8 5.9604644775390625e-08 ;
	setAttr ".sp" -type "double3" 2.7749999761581421 8 5.9604644775390625e-08 ;
createNode transform -n "body_geo" -p "geo";
	rename -uid "7987E685-45AE-4E86-2744-60B4833874AF";
	setAttr ".t" -type "double3" 0 8 0 ;
	setAttr -l on ".tx";
	setAttr -l on ".ty";
	setAttr -l on ".tz";
	setAttr -l on ".rx";
	setAttr -l on ".ry";
	setAttr -l on ".rz";
	setAttr -l on ".sx";
	setAttr -l on ".sy";
	setAttr -l on ".sz";
createNode mesh -n "body_geoShape" -p "body_geo";
	rename -uid "8A62E94C-4FD1-2981-DD61-D7881209D96B";
	setAttr -k off ".v";
	setAttr ".vir" yes;
	setAttr ".vif" yes;
	setAttr ".uvst[0].uvsn" -type "string" "map1";
	setAttr ".cuvs" -type "string" "map1";
	setAttr ".dcc" -type "string" "Diffuse";
	setAttr ".covm[0]"  0 1 1;
	setAttr ".cdvm[0]"  0 1 1;
	setAttr ".ndt" 0;
	setAttr ".vcs" 2;
createNode mesh -n "body_geoShapeOrig" -p "body_geo";
	rename -uid "051ABDC6-45CC-04D7-A591-B0A8FB05ED00";
	setAttr -k off ".v";
	setAttr ".io" yes;
	setAttr ".vir" yes;
	setAttr ".vif" yes;
	setAttr ".uvst[0].uvsn" -type "string" "map1";
	setAttr ".cuvs" -type "string" "map1";
	setAttr ".dcc" -type "string" "Diffuse";
	setAttr ".covm[0]"  0 1 1;
	setAttr ".cdvm[0]"  0 1 1;
	setAttr ".ndt" 0;
createNode transform -n "leg_geo" -p "geo";
	rename -uid "06C7E3F0-4C32-09D2-E0BD-2C883F83D418";
	setAttr ".t" -type "double3" 1 5 0 ;
	setAttr -l on ".tx";
	setAttr -l on ".ty";
	setAttr -l on ".tz";
	setAttr -l on ".rx";
	setAttr -l on ".ry";
	setAttr -l on ".rz";
	setAttr -l on ".sx";
	setAttr -l on ".sy";
	setAttr -l on ".sz";
createNode mesh -n "leg_geoShape" -p "leg_geo";
	rename -uid "4351EA48-4B0F-D1C5-13D0-A1A283DF9AA4";
	setAttr -k off ".v";
	setAttr ".vir" yes;
	setAttr ".vif" yes;
	setAttr ".uvst[0].uvsn" -type "string" "map1";
	setAttr ".cuvs" -type "string" "map1";
	setAttr ".dcc" -type "string" "Diffuse";
	setAttr ".covm[0]"  0 1 1;
	setAttr ".cdvm[0]"  0 1 1;
	setAttr ".ndt" 0;
	setAttr ".vcs" 2;
createNode mesh -n "leg_geoShapeOrig" -p "leg_geo";
	rename -uid "5BF5269E-4FA0-7BCB-A19B-B5A3EB49EC03";
	setAttr -k off ".v";
	setAttr ".io" yes;
	setAttr ".vir" yes;
	setAttr ".vif" yes;
	setAttr ".uvst[0].uvsn" -type "string" "map1";
	setAttr ".cuvs" -type "string" "map1";
	setAttr ".dcc" -type "string" "Diffuse";
	setAttr ".covm[0]"  0 1 1;
	setAttr ".cdvm[0]"  0 1 1;
	setAttr ".ndt" 0;
createNode transform -n "arm_geo" -p "geo";
	rename -uid "02B7E963-4F16-523D-4A59-468BDF9BDED6";
	setAttr ".t" -type "double3" 4 15.5 0 ;
	setAttr -l on ".tx";
	setAttr -l on ".ty";
	setAttr -l on ".tz";
	setAttr -l on ".rx";
	setAttr -l on ".ry";
	setAttr -l on ".rz";
	setAttr -l on ".sx";
	setAttr -l on ".sy";
	setAttr -l on ".sz";
createNode mesh -n "arm_geoShape" -p "arm_geo";
	rename -uid "60FEA360-4567-E46F-5357-F4A9FFA3057B";
	setAttr -k off ".v";
	setAttr ".vir" yes;
	setAttr ".vif" yes;
	setAttr ".uvst[0].uvsn" -type "string" "map1";
	setAttr ".cuvs" -type "string" "map1";
	setAttr ".dcc" -type "string" "Diffuse";
	setAttr ".covm[0]"  0 1 1;
	setAttr ".cdvm[0]"  0 1 1;
	setAttr ".ndt" 0;
	setAttr ".vcs" 2;
createNode mesh -n "arm_geoShapeOrig" -p "arm_geo";
	rename -uid "5C5F99BE-495A-0710-A9D2-4EA431EC5A15";
	setAttr -k off ".v";
	setAttr ".io" yes;
	setAttr ".vir" yes;
	setAttr ".vif" yes;
	setAttr ".uvst[0].uvsn" -type "string" "map1";
	setAttr ".cuvs" -type "string" "map1";
	setAttr ".dcc" -type "string" "Diffuse";
	setAttr ".covm[0]"  0 1 1;
	setAttr ".cdvm[0]"  0 1 1;
	setAttr ".ndt" 0;
createNode lightLinker -s -n "lightLinker1";
	rename -uid "4303594E-4CD8-E095-F478-C4B5B36C1D70";
	setAttr -s 2 ".lnk";
	setAttr -s 2 ".slnk";
createNode displayLayerManager -n "layerManager";
	rename -uid "B6B8CB73-4AAF-DB16-88E3-BCB8EDB0D8CC";
createNode displayLayer -n "defaultLayer";
	rename -uid "4685F2C4-4CFE-4A8A-6DB4-4389AF75A609";
	setAttr ".ufem" -type "stringArray" 0  ;
createNode renderLayerManager -n "renderLayerManager";
	rename -uid "C7C69FB9-4077-0ED0-C171-97BAAC5F2C90";
createNode renderLayer -n "defaultRenderLayer";
	rename -uid "01C3A2D5-4E0B-B6A7-1937-E98E5567A2FF";
	setAttr ".g" yes;
createNode ikRPsolver -n "ikRPsolver";
	rename -uid "FB6883D1-4049-FD7C-C305-D5AEE529EB42";
createNode reverse -n "foot_space_rev";
	rename -uid "97E1F6F8-48B0-DAF8-885D-6E9ABB783E67";
createNode multiplyDivide -n "knee_twist_md";
	rename -uid "9BE27E7C-4EA7-51A0-222A-488135F4B2B6";
	setAttr ".i2" -type "float3" 2 1 1 ;
createNode unitConversion -n "unitConversion1";
	rename -uid "F289D352-448D-5D4F-A481-B4A8A444390E";
	setAttr ".cf" 0.017453292519943295;
createNode animCurveUU -n "neck_jnt_scaleY";
	rename -uid "F6328A00-478E-8AA4-50BC-3D821B76587B";
	setAttr ".tan" 18;
	setAttr ".wgt" no;
	setAttr -s 3 ".ktv[0:2]"  -1 1.6 0 1 1 0.5;
createNode polyCylinder -n "polyCylinder1";
	rename -uid "B09954E6-40CF-4C9A-4FF4-3399DA6C83E2";
	setAttr ".r" 1.2;
	setAttr ".h" 16;
	setAttr ".sa" 16;
	setAttr ".sh" 24;
createNode polyCylinder -n "polyCylinder2";
	rename -uid "E818C632-47ED-9A9A-3CC2-F1B527C7FED7";
	setAttr ".r" 0.6;
	setAttr ".h" 9;
	setAttr ".sa" 12;
	setAttr ".sh" 16;
createNode polyCylinder -n "polyCylinder3";
	rename -uid "4AD56292-477B-9D3D-9B11-BAB018DBE672";
	setAttr ".ax" -type "double3" 1 0 0 ;
	setAttr ".r" 0.4;
	setAttr ".h" 5.5;
	setAttr ".sa" 12;
	setAttr ".sh" 16;
createNode skinCluster -n "skinCluster1";
	rename -uid "22D3796F-4864-5B31-CD3E-27A64440CDBE";
	setAttr -s 400 ".wl";
	setAttr ".wl[0:124].w"
		4 0 0.52558012558121781 1 0.25439549338504058 2 0.13842152447097633 
		3 0.081602856562765336
		4 0 0.52612255222866378 1 0.25384405964547208 2 0.13834631312010759 
		3 0.081687075005756601
		4 0 0.5264843184530501 1 0.25347651916517261 2 0.13829591855745546 
		3 0.081743243824321743
		4 0 0.52661122704303243 1 0.25334762953823003 2 0.13827819566517546 
		3 0.081762947753561993
		4 0 0.52648431902575199 1 0.25347651851694963 2 0.13829591850055437 
		3 0.081743243956744038
		4 0 0.52612255318603651 1 0.25384405852143715 2 0.138346313039407 
		3 0.081687075253119218
		4 0 0.52558012669046383 1 0.25439549196928396 2 0.13842152441767869 
		3 0.081602856922573588
		4 0 0.52493873854669004 1 0.25504807172824512 2 0.13850991634951412 
		3 0.08150327337555055
		4 0 0.52429566491268587 1 0.25570295498653872 2 0.13859795203576375 
		3 0.081403428065011621
		4 0 0.52374916886156686 1 0.25625994975126209 2 0.13867230349467596 
		3 0.081318577892495136
		4 0 0.5233833337504693 1 0.25663305097114147 2 0.138721837990746 
		3 0.081261777287643194
		4 0 0.52325473978928549 1 0.2567642440143959 2 0.13873920458956207 
		3 0.081241811606756476
		4 0 0.5233833330152442 1 0.25663305142110648 2 0.13872183819580469 
		3 0.081261777367844665
		4 0 0.52374916872873611 1 0.25625995003824631 2 0.13867230345941944 
		3 0.081318577773598105
		4 0 0.52429566418611717 1 0.2557029555897698 2 0.13859795218291468 
		3 0.081403428041198267
		4 0 0.52493873794650947 1 0.25504807233917298 2 0.13850991643195282 
		3 0.081503273282364785
		4 0 0.5417530211151087 1 0.25039985437640666 2 0.13193006151494582 
		3 0.075917062993538814
		4 0 0.5423628481256656 1 0.24978500666426529 2 0.13184962584346938 
		3 0.076002519366599713
		4 0 0.54276945189649162 1 0.24937533598199635 2 0.13179571433856735 
		3 0.076059497782944713
		4 0 0.54291206793923863 1 0.24923169790010058 2 0.13177675150259527 
		3 0.076079482658065509
		4 0 0.54276945253483166 1 0.24937533526384301 2 0.13179571428105163 
		3 0.076059497920273583
		4 0 0.54236284918992472 1 0.24978500542089591 2 0.13184962576480594 
		3 0.076002519624373432
		4 0 0.54175302233998923 1 0.25039985281583182 2 0.13193006147258385 
		3 0.075917063371595192
		4 0 0.54103167170729582 1 0.25112779489589243 2 0.13202455456294687 
		3 0.075815978833864914
		4 0 0.54030813693913327 1 0.25185865111306094 2 0.13211862379665207 
		3 0.075714588151153811
		4 0 0.5396930366179874 1 0.25248053408687865 2 0.13219803637222002 
		3 0.075628392922913901
		4 0 0.5392811601249573 1 0.25289723972002986 2 0.13225092457182641 
		3 0.075570675583186378
		4 0 0.53913636007258814 1 0.25304379186648385 2 0.13226946348761201 
		3 0.075550384573315948
		4 0 0.53928115927469933 1 0.25289724024126053 2 0.13225092480622364 
		3 0.075570675677816557
		4 0 0.53969303647985589 1 0.25248053439791895 2 0.13219803632677007 
		3 0.075628392795455066
		4 0 0.54030813611107797 1 0.25185865179502209 2 0.13211862396087776 
		3 0.075714588133022231
		4 0 0.54103167103215521 1 0.25112779557753301 2 0.13202455465105586 
		3 0.075815978739255732
		4 0 0.55972178056783173 1 0.24551892008787424 2 0.12481466621639871 
		3 0.069944633127895312
		4 0 0.56041041384905166 1 0.24483041877139902 2 0.12472848047846483 
		3 0.070030686901084563
		4 0 0.56086940213283254 1 0.24437185855924079 2 0.12467069562294457 
		3 0.070088043684982212
		4 0 0.5610303617584631 1 0.24421111404790807 2 0.12465036672975217 
		3 0.070108157463876622
		4 0 0.56086940284655429 1 0.24437185776116671 2 0.12467069556537394 
		3 0.070088043826905075
		4 0 0.5604104150353465 1 0.24483041739221162 2 0.12472848040346486 
		3 0.070030687168977104
		4 0 0.55972178192258148 1 0.24551891836412523 2 0.12481466618879256 
		3 0.069944633524500727
		4 0 0.55890684226717968 1 0.24633449334462662 2 0.12491586840858965 
		3 0.069842795979604008
		4 0 0.55808903173008906 1 0.24715380319205194 2 0.12501656548272624 
		3 0.069740599595132777
		4 0 0.5573934670899523 1 0.24785132123599335 2 0.12510153190074455 
		3 0.069653679773309857
		4 0 0.55692754811459988 1 0.2483188978471616 2 0.12515809717982349 
		3 0.069595456858415131
		4 0 0.5567637177327398 1 0.24848337718029978 2 0.12517792083964924 
		3 0.06957498424731122
		4 0 0.55692754712400916 1 0.24831889845671681 2 0.12515809744932271 
		3 0.069595456969951328
		4 0 0.55739346694829139 1 0.24785132157247045 2 0.1251015318426362 
		3 0.069653679636602045
		4 0 0.55808903078058369 1 0.24715380396812248 2 0.12501656566702204 
		3 0.069740599584271798
		4 0 0.55890684150425751 1 0.24633449410854499 2 0.12491586850293082 
		3 0.06984279588426659
		4 0 0.57975462331245531 1 0.23954552876755705 2 0.11701141550228386 
		3 0.063688432417703736
		4 0 0.58053558868004873 1 0.2387712700351525 2 0.1169189166670975 
		3 0.063774224617701145
		4 0 0.5810558912351883 1 0.23825585011611131 2 0.11685687650722264 
		3 0.063831382141477863
		4 0 0.58123830980030933 1 0.23807522254690547 2 0.11683504636001563 
		3 0.063851421292769536
		4 0 0.58105589203530772 1 0.2382558492268243 2 0.11685687645039605 
		3 0.06383138228747201
		4 0 0.58053559000519772 1 0.23877126850176181 2 0.11691891659795697 
		3 0.063774224895083595
		4 0 0.57975462481188966 1 0.23954552686091185 2 0.11701141549439152 
		3 0.063688432832806993
		4 0 0.57882989043044741 1 0.24046328552194593 2 0.11711997716637362 
		3 0.063586846881233006
		4 0 0.57790132414103179 1 0.24138589922894829 2 0.11722793674477658 
		3 0.063484839885243408
		4 0 0.57711110715552805 1 0.24217187912840976 2 0.11731898223115968 
		3 0.063398031484902528
		4 0 0.5765815537296094 1 0.24269901989040751 2 0.11737956871951855 
		3 0.063339857660464446
		4 0 0.57639530336333311 1 0.24288450252256594 2 0.11740079664696186 
		3 0.063319397467139008
		4 0 0.57658155256635901 1 0.24269902061068527 2 0.11737956903119481 
		3 0.063339857791760851
		4 0 0.57711110701347312 1 0.24217187949096761 2 0.11731898215729415 
		3 0.063398031338265021
		4 0 0.5779013230452863 1 0.24138590011838079 2 0.11722793695276142 
		3 0.063484839883571412
		4 0 0.57882988956447123 1 0.24046328638187953 2 0.1171199772675475 
		3 0.063586846786101769
		4 0 0.60215877998420042 1 0.23222169427148379 2 0.10845761194494086 
		3 0.05716191379937486
		4 0 0.60304795112671494 1 0.23134750092309869 2 0.10835822670652431 
		3 0.057246321243662059
		4 0 0.6036400151269905 1 0.23076591769943577 2 0.10829154213590175 
		3 0.05730252503767197
		4 0 0.60384753116876899 1 0.23056217197163834 2 0.10826807298268745 
		3 0.057322223876905186
		4 0 0.60364001602559036 1 0.23076591670651328 2 0.10829154208095354 
		3 0.057302525186942767
		4 0 0.60304795260865673 1 0.23134749921567788 2 0.10835822664620927 
		3 0.05724632152945619
		4 0 0.60215878164247061 1 0.23222169216190941 2 0.10845761196320285 
		3 0.057161914232417108
		4 0 0.6011051571889483 1 0.23325875282433237 2 0.10857419462001031 
		3 0.057061895366709095
		4 0 0.60004633337031166 1 0.23430222252861541 2 0.10869006126992357 
		3 0.056961382831149453
		4 0 0.59914460907224976 1 0.2351918888833657 2 0.10878771816655809 
		3 0.056875783877826463
		4 0 0.59853999272399327 1 0.23578894484904023 2 0.10885267397607394 
		3 0.056818388450892598
		4 0 0.59832727736096103 1 0.23599909977045233 2 0.10887542693315067 
		3 0.056798195935436023
		4 0 0.59853999134646418 1 0.23578894570977652 2 0.10885267433858455 
		3 0.056818388605174783
		4 0 0.59914460893510435 1 0.23519188927122128 2 0.10878771807304384 
		3 0.056875783720630589
		4 0 0.60004633209746705 1 0.23430222355564284 2 0.10869006150594433 
		3 0.056961382840945929
		4 0 0.60110515620188409 1 0.23325875379648026 2 0.10857419472862725 
		3 0.057061895273008471
		4 0 0.62727818062739837 1 0.22322896266903486 2 0.099098606183728802 
		3 0.050394250519837952
		4 0 0.62829381358800318 1 0.22223853192255208 2 0.098991810161565066 
		3 0.050475844327879563
		4 0 0.62896959877088798 1 0.22158014021289016 2 0.098920125307674564 
		3 0.050530135708547266
		4 0 0.62920636708762623 1 0.22134958487140699 2 0.098894891186254899 
		3 0.050549156854711938
		4 0 0.62896959978048705 1 0.22158013910334279 2 0.098920125256211952 
		3 0.050530135859958233
		4 0 0.62829381524444317 1 0.22223853002105018 2 0.09899181011408302 
		3 0.05047584462042369
		4 0 0.62727818245551703 1 0.2232289603384297 2 0.099098606236503683 
		3 0.050394250969549477
		4 0 0.62607357644821426 1 0.2244051336681242 2 0.099223814593074167 
		3 0.050297475290587319
		4 0 0.62486179185968271 1 0.22558990879011193 2 0.099348176564181517 
		3 0.050200122786023836
		4 0 0.62382882716352694 1 0.22660110661591487 2 0.09945292948433565 
		3 0.050117136736222603
		4 0 0.62313571103847298 1 0.2272802653341929 2 0.099522570669873425 
		3 0.0500614529574607
		4 0 0.62289176401372037 1 0.22751942291236554 2 0.099546958110271644 
		3 0.050041854963642239
		4 0 0.62313570939274443 1 0.22728026637527907 2 0.099522571093719425 
		3 0.050061453138257023
		4 0 0.62382882704004583 1 0.22660110702568176 2 0.0994529293663063 
		3 0.05011713656796616
		4 0 0.62486179037134626 1 0.22558990998533365 2 0.099348176833390756 
		3 0.050200122809929387
		4 0 0.62607357531913255 1 0.22440513477129673 2 0.099223814709691854 
		3 0.050297475199878885
		4 0 0.65548140520142195 1 0.21218140221391962 2 0.088899729498924857 
		3 0.043437463085733534
		4 0 0.65664370770951608 1 0.21105664051218773 2 0.088785165273119637 
		3 0.043514486505176503
		4 0 0.65741635469167126 1 0.21030971874409102 2 0.088708238070503806 
		3 0.04356568849373401
		4 0 0.65768692169321841 1 0.21004830680699041 2 0.088681153433118665 
		3 0.043583618066672575
		4 0 0.65741635582377556 1 0.21030971750568708 2 0.088708238024801114 
		3 0.043565688645736303
		4 0 0.6566437095550598 1 0.21105663839898281 2 0.088785165243880665 
		3 0.043514486802076743
		4 0 0.65548140720260129 1 0.21218139965050969 2 0.088899729597013977 
		3 0.043437463549875044
		4 0 0.65410113570103778 1 0.2135188926141291 2 0.089033976107616736 
		3 0.043345995577216245
		4 0 0.65271077243552045 1 0.21486813504918051 2 0.089167233795723069 
		3 0.043253858719575967
		4 0 0.65152410456007748 1 0.21602126360618626 2 0.08927941100952308 
		3 0.043175220824213212
		4 0 0.65072709276629404 1 0.21679655267732834 2 0.089353950400397411 
		3 0.043122404155980246
		4 0 0.65044643343553454 1 0.21706971518153112 2 0.089380045735669683 
		3 0.043103805647264591
		4 0 0.6507270907822198 1 0.2167965539527584 2 0.089353950898089424 
		3 0.04312240436693239
		4 0 0.65152410446450848 1 0.21602126402989313 2 0.089279410860957142 
		3 0.043175220644641223
		4 0 0.65271077068419114 1 0.21486813645121255 2 0.089167234104072124 
		3 0.043253858760524178
		4 0 0.65410113440643702 1 0.21351889386952225 2 0.089033976232615511 
		3 0.04334599549142526
		4 0 0.68712970004809726 1 0.19862795050739002 2 0.077866348728688015 
		3 0.036376000715824676
		4 0 0.68845941431582858 1 0.19735014466178996 2 0.077744046570681083 
		3 0.036446394451700434
		4 0 0.68934222948270385 1 0.19650274104435705 2 0.077661899405554402 
		3 0.036493130067384694
		4 0 0.68965116412462457 1 0.19620637887482725 2 0.077632972626000343 
		3 0.036509484374547839
		4 0 0.68934223074485867 1 0.19650273966836093 2 0.077661899368818052 
		3 0.036493130217962209
		4 0 0.68845941635641139 1 0.19735014232695286 2 0.077744046566950512 
		3 0.036446394749685092
		4 0 0.68712970220932346 1 0.1986279477139114 2 0.077866348885895942 
		3 0.036376001190869291
		4 0 0.68554799697378443 1 0.20015013542559149 2 0.078009600503160206 
		3 0.036292267097463984
		4 0 0.68395184530045683 1 0.20168866590535225 2 0.078151720705374877 
		3 0.036207768088815991
		4 0 0.68258725138497134 1 0.20300592908875889 2 0.078271291485408373 
		3 0.036135528040861342
		4 0 0.68166955625791248 1 0.20389279181953943 2 0.078350706087304767 
		3 0.036086945835243321
		4 0 0.68134617348371973 1 0.20420549936189519 2 0.078378500646159463 
		3 0.036069826508225634
		4 0 0.68166955384422701 1 0.20389279340283586 2 0.078350706673237985 
		3 0.036086946079699249;
	setAttr ".wl[125:249].w"
		4 0 0.68258725134028364 1 0.20300592951054747 2 0.078271291299011642 
		3 0.036135527850157348
		4 0 0.68395184322819602 1 0.20168866756257126 2 0.078151721059400089 
		3 0.036207768149832661
		4 0 0.68554799548891521 1 0.20015013685571928 2 0.078009600636509496 
		3 0.036292267018856079
		4 0 0.7225058892383559 1 0.18207895149898534 2 0.066076257604229333 
		3 0.029338901658429454
		4 0 0.72402095260231458 1 0.18063160057071428 2 0.065947022865182392 
		3 0.029400423961788848
		4 0 0.72502507530568883 1 0.17967351927931371 2 0.065860206670266527 
		3 0.029441198744730848
		4 0 0.72537613135540069 1 0.17933878116612559 2 0.065829633783205679 
		3 0.029455453695268016
		4 0 0.72502507669592753 1 0.17967351776571569 2 0.065860206646967012 
		3 0.02944119889138979
		4 0 0.72402095482501916 1 0.1806315980218082 2 0.065947022896572602 
		3 0.029400424256600003
		4 0 0.72250589151579947 1 0.1820789485072388 2 0.066076257837774155 
		3 0.029338902139187568
		4 0 0.72069959143653484 1 0.18380726413282322 2 0.066227591093723018 
		3 0.029265553336919017
		4 0 0.71887225540526811 1 0.1855587194353886 2 0.06637767497925412 
		3 0.029191350180089184
		4 0 0.71730640128773948 1 0.18706193981403091 2 0.066503893291419466 
		3 0.029127765606810102
		4 0 0.71625148487174473 1 0.18807589575891881 2 0.066587691216470304 
		3 0.029084928152866132
		4 0 0.71587938818485664 1 0.18843377983352694 2 0.066617013340586284 
		3 0.029069818641030247
		4 0 0.71625148191052201 1 0.1880758977502591 2 0.066587691906116506 
		3 0.029084928433102349
		4 0 0.7173064013306184 1 0.18706194020477027 2 0.066503893058716942 
		3 0.029127765405894391
		4 0 0.71887225294345791 1 0.18555872140725496 2 0.06637767538543192 
		3 0.029191350263855203
		4 0 0.72069958973871961 1 0.18380726575873307 2 0.066227591234571989 
		3 0.029265553267975239
		4 0 0.76167009183777445 1 0.16208739796576516 2 0.053729086519250978 
		3 0.022513423677209252
		4 0 0.76337889165956041 1 0.16046205513126074 2 0.053595120974244299 
		3 0.022563932234934525
		4 0 0.76450865036677684 1 0.15938888600733689 2 0.053505137774197804 
		3 0.022597325851688416
		4 0 0.7649031112212018 1 0.1590144516813268 2 0.05347345224205316 
		3 0.022608984855418297
		4 0 0.76450865186397121 1 0.15938888437410997 2 0.053505137770386957 
		3 0.022597325991531806
		4 0 0.76337889401532322 1 0.16046205241034511 2 0.053595121053023186 
		3 0.022563932521308512
		4 0 0.76167009413309461 1 0.16208739486097729 2 0.053729086849519644 
		3 0.022513424156408456
		4 0 0.75962625688142438 1 0.16403475856437563 2 0.053885972202345228 
		3 0.022453012351854765
		4 0 0.75755135410942986 1 0.16601540512484916 2 0.05404155860531247 
		3 0.022391682160408558
		4 0 0.75576754351441477 1 0.1677211124043686 2 0.05417238743576494 
		3 0.022338956645451727
		4 0 0.75456276328784766 1 0.16887466031975715 2 0.054259230935760926 
		3 0.022303345456634302
		4 0 0.75413722398095184 1 0.16928239328782643 2 0.054289615065352716 
		3 0.022290767665868984
		4 0 0.75456275962959218 1 0.16887466285445826 2 0.054259231743449612 
		3 0.022303345772499927
		4 0 0.75576754370259713 1 0.16772111271325879 2 0.054172387147711762 
		3 0.022338956436432193
		4 0 0.75755135118140093 1 0.16601540748156213 2 0.054041559068596146 
		3 0.022391682268440891
		4 0 0.75962625495698466 1 0.16403476039968085 2 0.053885972348362718 
		3 0.022453012294971833
		4 0 0.80418633875852286 1 0.13844302006999198 2 0.041214665690503173 
		3 0.01615597548098207
		4 0 0.80607586723451785 1 0.13664978929993693 2 0.04108040776228461 
		3 0.016193935703260644
		4 0 0.80732072220681328 1 0.13547005392425521 2 0.040990278979566426 
		3 0.01621894488936498
		4 0 0.80775454763916377 1 0.13505923995563757 2 0.040958552506837928 
		3 0.016227659898360863
		4 0 0.80732072375588015 1 0.13547005222193573 2 0.040990279002891206 
		3 0.016218945019292781
		4 0 0.80607586961218969 1 0.13664978650989276 2 0.041080407902865497 
		3 0.016193935975052118
		4 0 0.80418634088488627 1 0.13844301702729697 2 0.041214666138986764 
		3 0.016155975948830031
		4 0 0.80191582494404834 1 0.14060181967691776 2 0.041371993857057525 
		3 0.016110361521976403
		4 0 0.79959906239626655 1 0.14280901488921935 2 0.04152810486450343 
		3 0.016063817850010556
		4 0 0.79759785506936653 1 0.14471910723220396 2 0.041659423465035234 
		3 0.016023614233394313
		4 0 0.79624128736160815 1 0.14601574400996786 2 0.041746607963014271 
		3 0.015996360665409617
		4 0 0.79576117862804685 1 0.14647499232436276 2 0.041777113392308038 
		3 0.015986715655282261
		4 0 0.79624128282419149 1 0.14601574726644292 2 0.041746608897159476 
		3 0.01599636101220615
		4 0 0.79759785549117335 1 0.14471910737489921 2 0.041659423113727875 
		3 0.016023614020199639
		4 0 0.79959905892584293 1 0.14280901770731513 2 0.041528105385516698 
		3 0.016063817981325324
		4 0 0.80191582280077389 1 0.14060182171677746 2 0.041371994003530754 
		3 0.016110361478917947
		4 0 0.84864770357006725 1 0.11157404031162461 2 0.029188895152061037 
		3 0.010589360966247081
		4 0 0.85066716011520882 1 0.10965656172982334 2 0.029061718668272455 
		3 0.010614559486695417
		4 0 0.85199070728550375 1 0.10840176877977947 2 0.028976449081030274 
		3 0.010631074853686546
		4 0 0.85245067091539861 1 0.10796606146654993 2 0.028946453846302612 
		3 0.010636813771748922
		4 0 0.85199070878045835 1 0.1084017671091118 2 0.028976449139701755 
		3 0.010631074970728224
		4 0 0.85066716231279682 1 0.1096565590655493 2 0.029061718884466497 
		3 0.010614559737187368
		4 0 0.84864770521705524 1 0.11157403763754474 2 0.029188895735294988 
		3 0.010589361410105035
		4 0 0.84620429628364835 1 0.11389868363509792 2 0.029338147463110767 
		3 0.010558872618142865
		4 0 0.84369218719122596 1 0.11629382772491514 2 0.029486458650428541 
		3 0.010527526433430311
		4 0 0.841506792604793 1 0.11838158935001025 2 0.029611360479378714 
		3 0.010500257565818063
		4 0 0.84001720311550943 1 0.11980677943709872 2 0.029694347202229378 
		3 0.010481670245162408
		4 0 0.83948843138064888 1 0.12031310164640985 2 0.0297233944044356 
		3 0.010475072568505748
		4 0 0.84001719749218295 1 0.11980678363996712 2 0.029694348256907994 
		3 0.010481670610942033
		4 0 0.84150679338787948 1 0.11838158919550802 2 0.029611360061692026 
		3 0.010500257354920365
		4 0 0.84369218312008032 1 0.11629383107609212 2 0.029486459221050806 
		3 0.010527526582776787
		4 0 0.84620429396851227 1 0.11389868584006359 2 0.029338147602169899 
		3 0.010558872589254363
		4 0 0.89196779387272063 1 0.083260156957441989 2 0.018608077379029808 
		3 0.0061639717908076094
		4 0 0.8940197502201801 1 0.08130448893491761 2 0.01849760904223503 
		3 0.0061781518026671808
		4 0 0.89535402678423426 1 0.080034900436264114 2 0.018423700183081093 
		3 0.0061873725964205232
		4 0 0.8958157677460179 1 0.079595937215300699 2 0.018397732013155432 
		3 0.0061905630255259907
		4 0 0.89535402806645492 1 0.0800348989527742 2 0.018423700282583451 
		3 0.0061873726981874653
		4 0 0.89401975194419259 1 0.08130448669022966 2 0.018497609340340969 
		3 0.0061781520252367026
		4 0 0.89196779461140197 1 0.083260155096345573 2 0.018608078096560746 
		3 0.0061639721956917547
		4 0 0.88945886906544946 1 0.085656432280707198 2 0.018738064583711661 
		3 0.0061466340701317916
		4 0 0.88684930018928654 1 0.08815452565166719 2 0.018867573862126907 
		3 0.0061286002969194028
		4 0 0.88455413077848044 1 0.090356246611716262 2 0.018976882853268241 
		3 0.0061127397565350515
		4 0 0.88297631725006864 1 0.091872227600264839 2 0.019049619242197981 
		3 0.0061018359074686088
		4 0 0.88241360418304005 1 0.092413350398433389 2 0.01907509787754836 
		3 0.0060979475409782841
		4 0 0.88297631032303059 1 0.091872233018667759 2 0.019049620386948466 
		3 0.0061018362713532275
		4 0 0.88455413208832201 1 0.090356245978045216 2 0.018976882376471639 
		3 0.00611273955716097
		4 0 0.88684929549431635 1 0.088154529590964426 2 0.018867574461203636 
		3 0.006128600453515598
		4 0 0.88945886667459051 1 0.085656434566813738 2 0.018738064704986422 
		3 0.0061466340536092991
		4 0 0.92861018353394631 1 0.057629704215375388 2 0.010606647614646482 
		3 0.0031534646360318638
		4 0 0.93059982517465156 1 0.055719686355271185 2 0.010520267302532913 
		3 0.0031602211675444097
		4 0 0.93187782911672556 1 0.054494961485801685 2 0.010462648052967607 
		3 0.0031645613445051022
		4 0 0.93231722503759107 1 0.054074285005846157 2 0.010442436865238653 
		3 0.0031660530913241881
		4 0 0.93187783003874713 1 0.054494960340230644 2 0.010462648190875124 
		3 0.003164561430147002
		4 0 0.93059982615255321 1 0.055719684816852542 2 0.010520267672621398 
		3 0.0031602213579728388
		4 0 0.92861018296148268 1 0.057629703610659999 2 0.01060664843862338 
		3 0.0031534649892339867
		4 0 0.92613717063009759 1 0.06000909401087224 2 0.010708668568077295 
		3 0.0031450667909528078
		4 0 0.92351738752158785 1 0.062535753248289805 2 0.010810689188095761 
		3 0.0031361700420266263
		4 0 0.92117265990381081 1 0.064802073836299073 2 0.010897058404315244 
		3 0.0031282078555748697
		4 0 0.91953852466396313 1 0.066384170983578142 2 0.010954646135069329 
		3 0.0031226582173892619
		4 0 0.91895130597730146 1 0.066953191446061419 2 0.010974838244629664 
		3 0.0031206643320074758
		4 0 0.91953851613290005 1 0.066384177994197879 2 0.010954647318584278 
		3 0.0031226585543176343
		4 0 0.92117266192204239 1 0.0648020725128923 2 0.010897057887849365 
		3 0.0031282076772160177
		4 0 0.92351738215464196 1 0.062535757867300354 2 0.010810689786278234 
		3 0.0031361701917794432
		4 0 0.92613716825219072 1 0.060009096301490455 2 0.010708668663441509 
		3 0.0031450667828773413
		4 0 0.94983557495027227 1 0.042424078189120529 2 0.0061382663233672209 
		3 0.0016020805372400602
		4 0 0.95194803088551538 1 0.040375335810181406 2 0.006070989780150771 
		3 0.0016056435241525323
		4 0 0.95327890373305446 1 0.039086991738883352 2 0.0060262160477308393 
		3 0.0016078884803314031
		4 0 0.95373182507567267 1 0.038648990875628265 2 0.0060105319796386848 
		3 0.0016086520690605189
		4 0 0.95327890439217677 1 0.039086990836333747 2 0.006026216217152873 
		3 0.0016078885543366376
		4 0 0.95194803125050431 1 0.040375334849001791 2 0.0060709902104311994 
		3 0.0016056436900627178
		4 0 0.94983557309955069 1 0.042424078813255731 2 0.0061382672393574386 
		3 0.0016020808478361681
		4 0 0.94714005391587897 1 0.045044498902182609 2 0.0062179129369827803 
		3 0.0015975342449555201
		4 0 0.94419844289398414 1 0.04791129960164147 2 0.0062976850602530689 
		3 0.0015925724441214547
		4 0 0.94148899269422126 1 0.050557764370601978 2 0.006365240264463657 
		3 0.0015880026707131925
		4 0 0.93955705715364668 1 0.052447947356419257 2 0.0064102516502385154 
		3 0.0015847438396955698
		4 0 0.93885396549648636 1 0.053136454289723578 2 0.006426022053947089 
		3 0.0015835581598430681
		4 0 0.93955704586226907 1 0.052447957117963358 2 0.0064102528762444667 
		3 0.0015847441435232173
		4 0 0.94148899563995458 1 0.050557762137644034 2 0.0063652397101985345 
		3 0.0015880025122028904
		4 0 0.94419843622590072 1 0.047911305530865415 2 0.0062976856620431537 
		3 0.0015925725811906544
		4 0 0.94714005128634027 1 0.045044501461634266 2 0.0062179130115054392 
		3 0.0015975342405199961
		4 0 0.93488632111243397 1 0.057517432792904825 2 0.0062132786284956462 
		3 0.001382967466165657
		4 0 0.93908541163973713 1 0.053392830180928288 2 0.0061325791299126345 
		3 0.0013891790494220165
		4 0 0.9416536485400151 1 0.050875211845793925 2 0.0060781611911881715 
		3 0.0013929784230027388
		4 0 0.94251422590678524 1 0.050032536939670039 2 0.0060589860858759866 
		3 0.0013942510676688189
		4 0 0.94165365040796678 1 0.050875209663686451 2 0.0060781614197145117 
		3 0.0013929785086322379
		4 0 0.93908541388490696 1 0.053392827167924532 2 0.0061325797067668109 
		3 0.0013891792404017349
		4 0 0.93488632075608291 1 0.057517431573678508 2 0.0062132798492412437 
		3 0.0013829678209973685
		4 0 0.92930522896103596 1 0.06301338549775802 2 0.0063066738741444812 
		3 0.0013747116670615499
		4 0 0.92337983044855199 1 0.068903928216519028 2 0.0063590845983011535 
		3 0.0013571567366278635
		4 0 0.91843752085423869 1 0.073893221629243111 2 0.0063403542193126543 
		3 0.0013289032972056663;
	setAttr ".wl[250:374].w"
		4 0 0.9151974941587141 1 0.077203868924266297 2 0.0062951736887108577 
		3 0.001303463228308705
		4 0 0.91407445001120446 1 0.07835912549830322 2 0.0062730976884785147 
		3 0.0012933268020137315
		4 0 0.91519747518805761 1 0.077203886115793069 2 0.0062951751609100779 
		3 0.0013034635352393222
		4 0 0.91843752569019577 1 0.073893217785665516 2 0.0063403534181450125 
		3 0.001328903105993778
		4 0 0.92337981874915498 1 0.068903939073980791 2 0.0063590853058292452 
		3 0.0013571568710350037
		4 0 0.929305223392632 1 0.063013390988321996 2 0.0063066739602220274 
		3 0.0013747116588239293
		4 0 0.83293665119178839 1 0.15284052206734214 2 0.012025387364714287 
		3 0.0021974393761552461
		4 0 0.83760898242167214 1 0.14716703403902059 2 0.012823268832445689 
		3 0.0024007147068616152
		4 0 0.84094296669389157 1 0.14321994033583427 2 0.013305790743362508 
		3 0.0025313022269116848
		4 0 0.84214958813263574 1 0.14180928132034323 2 0.013465133565998126 
		3 0.0025759969810229427
		4 0 0.8409429684614379 1 0.1432199368100085 2 0.013305792150173117 
		3 0.0025313025783803211
		4 0 0.83760898237668457 1 0.14716703052548386 2 0.012823271707469117 
		3 0.0024007153903623617
		4 0 0.83293664259865918 1 0.15284052495287523 2 0.012025392033609512 
		3 0.0021974404148560598
		4 0 0.82801118066463486 1 0.15906237617054286 2 0.010977720696858175 
		3 0.0019487224679640279
		4 0 0.82387993234003631 1 0.16459486957355279 2 0.0098306459515977978 
		3 0.0016945521348131574
		4 0 0.82116940591492393 1 0.1685569313955623 2 0.0087953814114353577 
		3 0.0014782812780784864
		4 0 0.81986278537728108 1 0.17072312697885608 2 0.0080791530299707121 
		3 0.0013349346138920057
		4 0 0.81951594230790759 1 0.17137494976807516 2 0.0078240840885037792 
		3 0.0012850238355135346
		4 0 0.81986275679605758 1 0.1707231538296769 2 0.0080791545105768393 
		3 0.0013349348636887749
		4 0 0.82116941781415909 1 0.16855692159444863 2 0.0087953796472460457 
		3 0.001478280944146305
		4 0 0.82387991796790172 1 0.1645948839222508 2 0.0098306459952269207 
		3 0.0016945521146206532
		4 0 0.82801117640260735 1 0.15906238169665574 2 0.010977719668465181 
		3 0.0019487222322717094
		4 0 0.63247406676684925 1 0.34184042144932714 2 0.022475268224587765 
		3 0.0032102435592358085
		4 0 0.63739494352046988 1 0.33303773203609666 2 0.025756650112082363 
		3 0.0038106743313511635
		4 0 0.64080277567596833 1 0.32705158118785865 2 0.02791833800514704 
		3 0.0042273051310260006
		4 0 0.64202042352256816 1 0.32493438450197765 2 0.028669035923956844 
		3 0.0043761560514973107
		4 0 0.64080277839046018 1 0.32705157272247265 2 0.027918342822636728 
		3 0.0042273060644304195
		4 0 0.63739494594507018 1 0.33303771898256657 2 0.025756659076726144 
		3 0.0038106759956372115
		4 0 0.6324740635621029 1 0.34184040968479112 2 0.022475280971574179 
		3 0.0032102457815318306
		4 0 0.6269988518327072 1 0.35187095328645057 2 0.018585520667822847 
		3 0.0025446742130193819
		4 0 0.62200336525165767 1 0.36130860447152996 2 0.014753483813539884 
		3 0.0019345464632725151
		4 0 0.61832915142278455 1 0.36857983775105868 2 0.011622896131828171 
		3 0.0014681146943287052
		4 0 0.61631044820837066 1 0.37287565935938005 2 0.0096282086456109181 
		3 0.001185683786638429
		4 0 0.61571575707538406 1 0.3742403256737088 2 0.0089514400441598908 
		3 0.0010924772067472854
		4 0 0.61631042417941695 1 0.37287568205446986 2 0.009628209824265441 
		3 0.001185683941847675
		4 0 0.61832915993797222 1 0.36857983319464982 2 0.011622892667742009 
		3 0.0014681141996359462
		4 0 0.62200335248506922 1 0.3613086191229673 2 0.014753482186492604 
		3 0.0019345462054708358
		4 0 0.62699884691317465 1 0.35187096242571703 2 0.018585517045709703 
		3 0.0025446736153987102
		4 0 0.47656633916791002 1 0.4706431161383563 2 0.047754180844066629 
		3 0.0050363638496670506
		4 0 0.47450298126701623 1 0.462581199779668 2 0.056612392895753802 
		3 0.0063034260575620064
		4 0 0.47346054058567461 1 0.45687006575103628 2 0.062463547899695611 
		3 0.0072058457635933134
		4 0 0.47314917002738333 1 0.45482063124406247 2 0.064497626346603679 
		3 0.0075325723819505246
		4 0 0.47346053782750713 1 0.45687005441484208 2 0.062463560056066507 
		3 0.0072058477015843536
		4 0 0.4745029752125921 1 0.46258118013809307 2 0.056612415235283202 
		3 0.0063034294140317075
		4 0 0.47656632841109409 1 0.47064309155027267 2 0.047754211917521404 
		3 0.0050363681211117563
		4 0 0.48004653415916548 1 0.4789450730260924 2 0.037323301108201985 
		3 0.0036850917065401625
		4 0 0.4851365858036677 1 0.48513658580366759 2 0.027216732993710187 
		3 0.0025100953989545581
		4 0 0.48950846161954903 1 0.48950846161954903 2 0.019305743403694602 
		3 0.0016773333572073093
		4 0 0.49214001493694309 1 0.49214001493694298 2 0.014509835207780855 
		3 0.0012101349183330848
		4 0 0.49299913417652352 1 0.49299913417652375 2 0.012938266590194676 
		3 0.001063465056757923
		4 0 0.49214001422556886 1 0.49214001422556886 2 0.014509836500154631 
		3 0.0012101350487076917
		4 0 0.48950846580147334 1 0.48950846580147334 2 0.01930573580852301 
		3 0.0016773325885304179
		4 0 0.48513658874079579 1 0.48513658874079568 2 0.027216727694661894 
		3 0.0025100948237466946
		4 0 0.48004653810220677 1 0.47894507992472124 2 0.037323291450909797 
		3 0.0036850905221621714
		4 0 0.3221934442315455 1 0.52973621915005609 2 0.13771634015654907 
		3 0.010353996461849287
		4 0 0.32045967881106918 1 0.51423743833901236 2 0.15275534378168565 
		3 0.012547539068232808
		4 0 0.31884432608966651 1 0.50488215246121337 2 0.16217080365235823 
		3 0.014102717796761914
		4 0 0.31821244378688579 1 0.50176300681026653 2 0.16535924511973391 
		3 0.014665304283113819
		4 0 0.3188443236533981 1 0.50488213280128968 2 0.16217082242333114 
		3 0.014102721121981113
		4 0 0.32045967621332155 1 0.51423739930411927 2 0.1527553796370977 
		3 0.012547544845461604
		4 0 0.32219344603784933 1 0.52973615652481498 2 0.13771639353937382 
		3 0.010354003897961877
		4 0 0.32260988877379038 1 0.55090475806549877 2 0.11850167258295312 
		3 0.0079836805777578346
		4 0 0.32007178294940392 1 0.57630494518936937 2 0.097758853909580501 
		3 0.0058644179516463011
		4 0 0.3139737969284368 1 0.60259080299755319 2 0.079155846925173676 
		3 0.004279553148836524
		4 0 0.30664686531288865 1 0.62365148473534338 2 0.066364928566817902 
		3 0.0033367213849500592
		4 0 0.30320858218302343 1 0.63192545445420578 2 0.061837098915420795 
		3 0.0030288644473499722
		4 0 0.30664687831328352 1 0.62365146774625624 2 0.066364932229253035 
		3 0.003336721711207251
		4 0 0.31397378342818238 1 0.60259083716562811 2 0.079155827798800163 
		3 0.0042795516073893588
		4 0 0.32007178414278742 1 0.57630495685294236 2 0.09775884208935752 
		3 0.00586441691491278
		4 0 0.32260988803237922 1 0.55090477959975948 2 0.11850165389079433 
		3 0.0079836784770668818
		4 0 0.11808465633939559 1 0.52001351893134939 2 0.34116622387665013 
		3 0.020735600852604976
		4 0 0.12298406970762568 1 0.50291270852206438 2 0.349599972839025 
		3 0.024503248931285016
		4 0 0.12581168604049933 1 0.49285119965584429 2 0.35417858174351025 
		3 0.027158532560146106
		4 0 0.12672942810074558 1 0.48954010360935102 2 0.35561385583100757 
		3 0.028116612458895962
		4 0 0.12581169292706962 1 0.49285117908972093 2 0.35417858969893989 
		3 0.02715853828426959
		4 0 0.12298408414127786 1 0.50291266712090021 2 0.34959998978335743 
		3 0.024503258954464473
		4 0 0.11808468118674988 1 0.5200134511503105 2 0.34116625370330383 
		3 0.020735613959635909
		4 0 0.11106261119140987 1 0.54420131190329402 2 0.32811745059104641 
		3 0.016618626314249679
		4 0 0.10233576299332831 1 0.57428327166660009 2 0.31051297422251017 
		3 0.01286799111756151
		4 0 0.093221390224824383 1 0.6061641348763962 2 0.29062895550853241 
		3 0.0099855193902471072
		4 0 0.086036939104318699 1 0.63181454781596724 2 0.27393181766291402 
		3 0.0082166954168000818
		4 0 0.083272813052428174 1 0.64182801720593163 2 0.26727290890137101 
		3 0.0076262608402691426
		4 0 0.08603694887138276 1 0.63181453297920587 2 0.27393182182923853 
		3 0.0082166963201727363
		4 0 0.093221376288266267 1 0.60616417391300048 2 0.29062893340769602 
		3 0.0099855163910373482
		4 0 0.10233576100521118 1 0.5742832876351831 2 0.31051296196375283 
		3 0.012867989395852902
		4 0 0.1110626039005939 1 0.54420133695975104 2 0.32811743650368796 
		3 0.01661862263596714
		4 0 0.037656109570152176 1 0.45853818916217443 2 0.46091915627679891 
		3 0.042886544990874451
		4 0 0.040982751922916845 1 0.45152939788027346 2 0.45698108316792263 
		3 0.050506767028887109
		4 0 0.043047659176042835 1 0.44657221542335424 2 0.45455099444730995 
		3 0.055829130953293039
		4 0 0.043742785526555784 1 0.44478908490789887 2 0.45372928369893512 
		3 0.057738845866610058
		4 0 0.043047664097062024 1 0.44657220489172905 2 0.45455098863069821 
		3 0.055829142380510698
		4 0 0.040982761662942659 1 0.45152937930607168 2 0.4569810718102808 
		3 0.050506787220704868
		4 0 0.037656124857425199 1 0.45853816477302034 2 0.46091913864829548 
		3 0.042886571721259023
		4 0 0.033373970101430846 1 0.46594461328371856 2 0.4661940708067176 
		3 0.03448734580813298
		4 0 0.028737912136853248 1 0.47228655450872059 2 0.47216445278115976 
		3 0.026811080573266394
		4 0 0.024604554766092666 1 0.47765710864915223 2 0.47677901028252645 
		3 0.020959326302228583
		4 0 0.021766571119516302 1 0.48136850306172096 2 0.47945797227864706 
		3 0.017406953540115663
		4 0 0.020759905461269827 1 0.48270735524999869 2 0.48030279335598403 
		3 0.016229945932747406
		4 0 0.021766574859438226 1 0.48136850053171815 2 0.47945796895011183 
		3 0.017406955658731845
		4 0 0.024604548969543873 1 0.4776571150501614 2 0.47677901587521976 
		3 0.020959320105074855
		4 0 0.028737910992001424 1 0.47228655697117455 2 0.47216445487204928 
		3 0.026811077164774728
		4 0 0.033373965923903764 1 0.46594461965607964 2 0.46619407614042796 
		3 0.034487338279588546
		4 0 0.017079981541774533 1 0.30555856527885517 2 0.54620874723362101 
		3 0.13115270594574932
		4 0 0.018088714859232063 1 0.29551132567559824 2 0.5401288170185139 
		3 0.14627114244665582
		4 0 0.018699347715413008 1 0.2888363328741364 2 0.53605303865136522 
		3 0.15641128075908545
		4 0 0.018901855162982852 1 0.28650340071222241 2 0.53462185465482204 
		3 0.15997288946997262
		4 0 0.018699349410938679 1 0.28883632218943478 2 0.53605302667439303 
		3 0.15641130172523349
		4 0 0.018088718330881062 1 0.29551130771509948 2 0.54012879338951025 
		3 0.14627118056450911
		4 0 0.017079987252038891 1 0.30555854455931897 2 0.54620870948272893 
		3 0.13115275870591314
		4 0 0.015743554150162896 1 0.31741771051673451 2 0.55330391602411466 
		3 0.113534819308988
		4 0 0.014252303801956301 1 0.32915549936909733 2 0.56026161084370685 
		3 0.096330585985239595
		4 0 0.012874464730740063 1 0.33888051769345678 2 0.56601878760767577 
		3 0.082226229968127326
		4 0 0.011901376348934029 1 0.34519057994453317 2 0.56978645473787704 
		3 0.07312158896865574
		4 0 0.011550704042985544 1 0.34735941214314786 2 0.57109477069387549 
		3 0.06999511311999114
		4 0 0.011901378423404479 1 0.34519059619493286 2 0.56978643171815091 
		3 0.073121593663511772
		4 0 0.012874462347898694 1 0.33888051865142516 2 0.56601880402006688 
		3 0.082226214980609252
		4 0 0.014252303840152731 1 0.32915551316023905 2 0.56026160548123438 
		3 0.096330577518373914
		4 0 0.01574355282782779 1 0.31741772156668546 2 0.55330392259885963 
		3 0.11353480300662715
		4 0 0.0073567085812098129 1 0.10363254807157272 2 0.54337763302227848 
		3 0.34563311032493899
		4 0 0.007401630022218603 1 0.098916243959485992 2 0.53324756187584199 
		3 0.3604345641424534
		4 0 0.0074164049794208679 1 0.095854833527387995 2 0.52695098472235224 
		3 0.36977777677083895
		4 0 0.0074188916677891464 1 0.094797613871083056 2 0.52482823496285691 
		3 0.37295525949827091
		4 0 0.0074164053140167588 1 0.095854830429141724 2 0.52695096990788459 
		3 0.36977779434895697
		4 0 0.0074016308184220994 1 0.09891623973395626 2 0.53324753223597043 
		3 0.36043459721165116
		4 0 0.0073567101554514033 1 0.10363254623056233 2 0.54337758516018075 
		3 0.34563315845380549;
	setAttr ".wl[375:399].w"
		4 0 0.0072648205169782753 1 0.10938370352850457 2 0.55644175879902624 
		3 0.326909717155491
		4 0 0.0071258146623917841 1 0.11530033352508939 2 0.57074519438399862 
		3 0.30682865742852022
		4 0 0.0069670348519850975 1 0.12040178126569231 2 0.58386603031888995 
		3 0.28876515356343269
		4 0 0.006838256319597065 1 0.12382765875357168 2 0.59315203087739121 
		3 0.27618205404944013
		4 0 0.006788509481785064 1 0.12502969025010111 2 0.59651266353000754 
		3 0.27166913673810633
		4 0 0.0068382577504810787 1 0.12382767662161637 2 0.59315200983159044 
		3 0.27618205579631211
		4 0 0.0069670339627749085 1 0.1204017772670575 2 0.58386605268675706 
		3 0.28876513608341059
		4 0 0.0071258152189674837 1 0.11530034466308085 2 0.57074519551759284 
		3 0.30682864460035886
		4 0 0.0072648204099267678 1 0.10938370898798329 2 0.5564417715816824 
		3 0.32690969902040762
		4 0 0.0031578851858901445 1 0.031210995507065832 2 0.48281555965352208 
		3 0.48281555965352196
		4 0 0.0030819623951943323 1 0.029614186188535577 2 0.48365192570813503 
		3 0.48365192570813503
		4 0 0.003032603132223307 1 0.028613941723169681 2 0.48417672757230357 
		3 0.48417672757230357
		4 0 0.0030155247308216548 1 0.028274577990281807 2 0.48435494863944828 
		3 0.48435494863944828
		4 0 0.0030326032109163699 1 0.028613941232540571 2 0.48417672777827153 
		3 0.48417672777827153
		4 0 0.0030819626226524809 1 0.02961418592347994 2 0.48365192572693383 
		3 0.48365192572693383
		4 0 0.0031578857267594972 1 0.031210996933562801 2 0.48281555866983888 
		3 0.48281555866983888
		4 0 0.0032506944636458033 1 0.033264334553849938 2 0.48174248549125226 
		3 0.48174248549125204
		4 0 0.0033424663832233733 1 0.035475054121754453 2 0.4812885850965512 
		3 0.47989389439847097
		4 0 0.0034154830217538313 1 0.037444718124740907 2 0.48194988310020326 
		3 0.477189915753302
		4 0 0.0034615615456405672 1 0.038812408531477334 2 0.48292699645511705 
		3 0.47479903346776503
		4 0 0.0034771906600175369 1 0.039302837928637681 2 0.4833721562480634 
		3 0.47384781516328139
		4 0 0.0034615624413276229 1 0.038812417221732606 2 0.48292699280940815 
		3 0.47479902752753161
		4 0 0.0034154826390582864 1 0.037444715717655126 2 0.48194988601036448 
		3 0.47718991563292218
		4 0 0.0033424668355375971 1 0.035475059192957861 2 0.48128858346395126 
		3 0.47989389050755332
		4 0 0.0032506945520567785 1 0.033264336565359105 2 0.48174248444129203 
		3 0.48174248444129203;
	setAttr -s 4 ".pm";
	setAttr ".pm[0]" -type "matrix" 0 -0 1 -0 0.98893635286829751 -0.14834045293024478 -0 0
		 0.14834045293024478 0.98893635286829751 0 -0 -9.8893635286829742 1.4834045293024478 -0 1;
	setAttr ".pm[1]" -type "matrix" 0 -0 1 -0 0.99875233887784454 0.049937616943891996 -0 0
		 -0.049937616943891996 0.99875233887784454 0 -0 -11.970046781450968 -0.89887710499005724 -3.6977854932234923e-32 1;
	setAttr ".pm[2]" -type "matrix" 0 -0 1 -0 0.99503719020998893 0.0995037190210004 -0 0
		 -0.0995037190210004 0.99503719020998893 0 -0 -13.910619919135645 -1.5920595043360031 -4.4373425918681921e-32 1;
	setAttr ".pm[3]" -type "matrix" 1 -0 0 -0 -0 0.99999999999999978 2.3592239273284567e-16 0
		 0 -2.3592239273284567e-16 0.99999999999999978 -0 -3.8142265106866513e-32 -15.999999999999996 -3.1918911957973235e-15 1;
	setAttr ".gm" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 0 8 0 1;
	setAttr -s 4 ".ma";
	setAttr -s 4 ".dpf[0:3]"  4 4 4 4;
	setAttr -s 4 ".lw";
	setAttr -s 4 ".lw";
	setAttr ".mi" 4;
	setAttr ".bm" 1;
	setAttr ".ucm" yes;
	setAttr -s 4 ".ifcl";
	setAttr -s 4 ".ifcl";
createNode dagPose -n "bindPose1";
	rename -uid "ABABA5E2-446F-4021-6BF5-D9925192AAD5";
	setAttr -s 6 ".wm";
	setAttr ".wm[0]" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1;
	setAttr ".wm[1]" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1;
	setAttr -s 6 ".xm";
	setAttr ".xm[0]" -type "matrix" "xform" 1 1 1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 1 0 0 0 1 1 1 1 yes;
	setAttr ".xm[1]" -type "matrix" "xform" 1 1 1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 1 0 0 0 1 1 1 1 yes;
	setAttr ".xm[2]" -type "matrix" "xform" 1 1 1 0 -0 0 0 0 10 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 0 1 0.53580324115533418 0.46142701131104019 0.53580324115533418 0.46142701131104019 1
		 1 1 yes;
	setAttr ".xm[3]" -type "matrix" "xform" 1 1 1 0 0 0 0 2.0223748416156684 -3.3306690738754696e-16
		 3.6977854932234928e-32 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0 0 -0.099260448536102081 0.99506148722398646 1
		 1 1 yes;
	setAttr ".xm[4]" -type "matrix" "xform" 1 1 1 0 0 -1.110223024625156e-16 0 2.0024984394500791
		 -6.3837823915946501e-16 7.3955709864469854e-33 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 
		0 0 -0.024852569307531363 0.9996911271982033 1 1 1 yes;
	setAttr ".xm[5]" -type "matrix" "xform" 1 1 1 0 0 0 0 2.0099751242241779 2.6645352591003757e-15
		 -6.23116081181541e-33 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 -0.47447241252231931 -0.52428611440247974 -0.47447241252231931 0.52428611440247974 1
		 1 1 yes;
	setAttr -s 6 ".m";
	setAttr -s 6 ".p";
	setAttr -s 6 ".g[0:5]" yes yes no no no no;
	setAttr ".bp" yes;
createNode skinCluster -n "skinCluster2";
	rename -uid "D63F88BF-4D07-E373-22A6-FAA8AED59F6A";
	setAttr -s 204 ".wl";
	setAttr ".wl[0:166].w"
		3 0 0.00040876189140946252 1 0.49979561905429526 2 0.49979561905429526
		3 0 0.00039884926535126424 1 0.49980057536732442 2 0.49980057536732442
		3 0 0.0003953109946996703 1 0.49980234450265015 2 0.49980234450265015
		3 0 0.00039884926535126451 1 0.49980057536732442 2 0.49980057536732442
		3 0 0.00040876189140946322 1 0.49979561905429526 2 0.49979561905429526
		3 0 0.00042291116044926037 1 0.49978854441977538 2 0.49978854441977538
		3 0 0.00043780781414729035 1 0.49978109609292637 2 0.49978109609292637
		3 0 0.0004492175789972821 1 0.49977539121050135 2 0.49977539121050135
		3 0 0.00045350560640452299 1 0.49977324719679778 2 0.49977324719679778
		3 0 0.00044921757899728156 1 0.49977539121050135 2 0.49977539121050135
		3 0 0.00043780781414728986 1 0.49978109609292637 2 0.49978109609292637
		3 0 0.00042291116044925961 1 0.49978854441977538 2 0.49978854441977538
		3 0 0.00024049893685526173 1 0.50029134299111089 2 0.49946815807203393
		3 0 0.00023322744576657634 1 0.4998833862771167 2 0.4998833862771167
		3 0 0.00023058012373462116 1 0.49988470993813267 2 0.49988470993813267
		3 0 0.00023322744576657669 1 0.4998833862771167 2 0.4998833862771167
		3 0 0.00024049893685526225 1 0.50029134299111089 2 0.49946815807203393
		3 0 0.00024884140538189268 1 0.50515082407665746 2 0.4946003345179607
		3 0 0.00025474172355249993 1 0.51563829634278913 2 0.48410696193365832
		3 0 0.00025719944183516785 1 0.52706992253338614 2 0.4726728780247787
		3 0 0.00025764509529049021 1 0.53208792871765687 2 0.46765442618705261
		3 0 0.00025719944183516741 1 0.52706992253338614 2 0.47267287802477864
		3 0 0.00025474172355249933 1 0.51563829634278913 2 0.48410696193365843
		3 0 0.00024884140538189198 1 0.50515082407665746 2 0.4946003345179607
		3 0 0.00086818101183144033 1 0.75950210073844415 2 0.23962971824972443
		3 0 0.00094156193027780796 1 0.72807442369125874 2 0.27098401437846353
		3 0 0.00096504977075959281 1 0.71706731808679225 2 0.28196763214244824
		3 0 0.00094156193027780893 1 0.72807442369125874 2 0.27098401437846353
		3 0 0.00086818101183144196 1 0.75950210073844404 2 0.23962971824972459
		3 0 0.00074580532061606852 1 0.80511531907785339 2 0.19413887560153054
		3 0 0.00059947563898091313 1 0.85249185503037894 2 0.14690866933064012
		3 0 0.00048053139702748448 1 0.88698241987227722 2 0.1125370487306952
		3 0 0.00043545030036798427 1 0.89929071572553565 2 0.10027383397409638
		3 0 0.00048053139702748372 1 0.88698241987227744 2 0.11253704873069513
		3 0 0.00059947563898091161 1 0.85249185503037928 2 0.14690866933063987
		3 0 0.00074580532061606646 1 0.80511531907785361 2 0.19413887560153031
		3 0 0.0027889393099736304 1 0.92527438901859416 2 0.071936671671432265
		3 0 0.0033840300051962537 1 0.90413735463258282 2 0.092478615362220934
		3 0 0.0035941971920457581 1 0.89612531843190446 2 0.10028048437604976
		3 0 0.0033840300051962576 1 0.90413735463258271 2 0.092478615362220989
		3 0 0.002788939309973636 1 0.92527438901859405 2 0.071936671671432362
		3 0 0.0019536317578829334 1 0.95161015389964843 2 0.046436214342468675
		3 0 0.0011524970347947246 1 0.97369136080827567 2 0.025156142156929597
		3 0 0.00064056280440921351 1 0.98625444622157321 2 0.013104990974017652
		3 0 0.00047934832451617646 1 0.98994875243069003 2 0.0095718992447938935
		3 0 0.00064056280440921167 1 0.98625444622157321 2 0.013104990974017622
		3 0 0.0011524970347947219 1 0.97369136080827579 2 0.025156142156929559
		3 0 0.0019536317578829287 1 0.95161015389964854 2 0.046436214342468585
		3 0 0.0085766540583994463 1 0.96379713573288406 2 0.027626210208716386
		3 0 0.01097229432059311 1 0.95058715555561324 2 0.038440550123793694
		3 0 0.011835428164930939 1 0.94544196127635527 2 0.042722610558713646
		3 0 0.010972294320593124 1 0.95058715555561313 2 0.038440550123793743
		3 0 0.0085766540583994549 1 0.96379713573288417 2 0.027626210208716414
		3 0 0.0053501684434451918 1 0.97937727219697968 2 0.015272559359575147
		3 0 0.0024827899302224282 1 0.99128485510044362 2 0.0062323549693340235
		3 0 0.00089602465546412139 1 0.99706806964806161 2 0.0020359056964743129
		3 0 0.00048346900389713141 1 0.99845871096305328 2 0.0010578200330494678
		3 0 0.00089602465546411792 1 0.99706806964806161 2 0.0020359056964743046
		3 0 0.0024827899302224199 1 0.99128485510044351 2 0.0062323549693340018
		3 0 0.0053501684434451779 1 0.97937727219697979 2 0.015272559359575114
		3 0 0.028645033182149966 1 0.95779056469185853 2 0.013564402125991495
		3 0 0.036505852438360034 1 0.94380973257244272 2 0.019684414989197277
		3 0 0.039253834290857048 1 0.93859449979126441 2 0.022151665917878555
		3 0 0.036505852438360034 1 0.94380973257244272 2 0.019684414989197277
		3 0 0.028645033182149966 1 0.95779056469185853 2 0.013564402125991495
		3 0 0.017490564656553263 1 0.97567576193298466 2 0.0068336734104619866
		3 0 0.0071308826894780795 1 0.99061693620602076 2 0.0022521811045011953
		3 0 0.0016353663924820387 1 0.99792951278599651 2 0.0004351208215213613
		3 0 0.00048392271485894311 1 0.99939561932321941 2 0.00012045796192167835
		3 0 0.0016353663924820387 1 0.99792951278599651 2 0.0004351208215213613
		3 0 0.0071308826894780795 1 0.99061693620602076 2 0.0022521811045011953
		3 0 0.017490564656553263 1 0.97567576193298466 2 0.0068336734104619866
		3 0 0.10179067787924724 1 0.89068193887160585 2 0.007527383249146825
		3 0 0.12100872547784854 1 0.8679189691433653 2 0.011072305378786203
		3 0 0.12713679879873549 1 0.86035412185171123 2 0.01250907934955333
		3 0 0.12100872547784854 1 0.8679189691433653 2 0.011072305378786203
		3 0 0.10179067787924724 1 0.89068193887160585 2 0.007527383249146825
		3 0 0.069060438922072503 1 0.92727988487720747 2 0.0036596762007200458
		3 0 0.030163373117534833 1 0.96876525686048787 2 0.0010713700219773395
		3 0 0.0051113380304096826 1 0.99476120518058764 2 0.00012745678900273131
		3 0 0.00048397606244365577 1 0.99950560429496382 2 1.0419642592613944e-05
		3 0 0.0051113380304096826 1 0.99476120518058764 2 0.00012745678900273131
		3 0 0.030163373117534833 1 0.96876525686048787 2 0.0010713700219773395
		3 0 0.069060438922072503 1 0.92727988487720747 2 0.0036596762007200458
		3 0 0.30175572037674198 1 0.69427564763603422 2 0.0039686319872237821
		3 0 0.31789165237307204 1 0.67620051728701569 2 0.0059078303399122296
		3 0 0.32227740573432401 1 0.67101693357375658 2 0.0067056606919194154
		3 0 0.31789165237307204 1 0.67620051728701569 2 0.0059078303399122296
		3 0 0.30175572037674198 1 0.69427564763603422 2 0.0039686319872237821
		3 0 0.2630610265529994 1 0.7350331690682993 2 0.0019058043787012701
		3 0 0.17856135372120041 1 0.82088763002055587 2 0.00055101625824377986
		3 0 0.045375539427333411 1 0.95457229236428065 2 5.2168208385848622e-05
		3 0 0.00048398122057418113 1 0.99951569198069834 2 3.2679872758135818e-07
		3 0 0.045375539427333411 1 0.95457229236428065 2 5.2168208385848622e-05
		3 0 0.17856135372120041 1 0.82088763002055587 2 0.00055101625824377986
		3 0 0.2630610265529994 1 0.7350331690682993 2 0.0019058043787012701
		3 0 0.49722124052892985 1 0.50066830247034144 2 0.0021104570007287582
		3 0 0.4962311893811811 1 0.50053029949957095 2 0.0032385111192479226
		3 0 0.49583986451444617 1 0.5004516726567656 2 0.0037084628287881675
		3 0 0.4962311893811811 1 0.50053029949957095 2 0.0032385111192479226
		3 0 0.49722124052893013 1 0.50066830247034122 2 0.0021104570007287591
		3 0 0.49838111829737991 1 0.50067037422844562 2 0.00094850747417447303
		3 0 0.49931028588316922 1 0.50045004746736399 2 0.00023966664946675249
		3 0 0.49983915110976679 1 0.5001435125772471 2 1.7336312986089111e-05
		2 0 0.5 1 0.5
		3 0 0.49983915110976679 1 0.5001435125772471 2 1.7336312986089111e-05
		3 0 0.49931028588316922 1 0.50045004746736399 2 0.00023966664946675249
		3 0 0.49838111829737991 1 0.50067037422844562 2 0.00094850747417447303
		3 0 0.68781121031225456 1 0.31083717776949593 2 0.0013516119182494814
		3 0 0.66971170037200267 1 0.32827125510138033 2 0.0020170445266170008
		3 0 0.66458515549124397 1 0.33312318382702816 2 0.002291660681727719
		3 0 0.66971170037200267 1 0.32827125510138033 2 0.0020170445266170008
		3 0 0.68781121031225456 1 0.31083717776949593 2 0.0013516119182494814
		3 0 0.72921139854300709 1 0.27014153793453743 2 0.00064706352245550184
		3 0 0.81720836185989476 1 0.1826053332990567 2 0.00018630484104857696
		3 0 0.95459318945578531 1 0.04538955717939297 2 1.7253364821690871e-05
		3 0 0.99969491981612957 1 0.00030501209084328869 2 6.8093027124807583e-08
		3 0 0.95459318945578531 1 0.04538955717939297 2 1.7253364821690871e-05
		3 0 0.81720836185989476 1 0.1826053332990567 2 0.00018630484104857696
		3 0 0.72921139854300709 1 0.27014153793453743 2 0.00064706352245550184
		3 0 0.88970797195278106 1 0.10944264395648781 2 0.00084938409073120425
		3 0 0.8677518051678571 1 0.13099030660806049 2 0.0012578882240822586
		3 0 0.86062314265179152 1 0.13795234996475494 2 0.0014245073834535475
		3 0 0.8677518051678571 1 0.13099030660806049 2 0.0012578882240822586
		3 0 0.88970797195278106 1 0.10944264395648781 2 0.00084938409073120425
		3 0 0.92619550249627647 1 0.073396301237112341 2 0.00040819626661122116
		3 0 0.96860883337883119 1 0.03127458431177977 2 0.00011658230938907986
		3 0 0.99517065500835655 1 0.0048167394054918419 2 1.2605586151568274e-05
		3 0 0.99969429912148344 1 0.0003050117075449064 2 6.8917097164773673e-07
		3 0 0.99517065500835655 1 0.0048167394054918419 2 1.2605586151568274e-05
		3 0 0.96860883337883119 1 0.03127458431177977 2 0.00011658230938907986
		3 0 0.92619550249627647 1 0.073396301237112341 2 0.00040819626661122116
		3 0 0.96724097831821354 1 0.032293348555721559 2 0.00046567312606496044
		3 0 0.95745224827225139 1 0.041860398236607733 2 0.00068735349114093459
		3 0 0.95395319346651697 1 0.045268876044789519 2 0.00077793048869349542
		3 0 0.95745224827225139 1 0.041860398236607733 2 0.00068735349114093394
		3 0 0.96724097831821354 1 0.032293348555721559 2 0.00046567312606495996
		3 0 0.98065189716683776 1 0.019120609386055212 2 0.00022749344710709028
		3 0 0.99260589329323345 1 0.0073236689539076553 2 7.0437752858970671e-05
		3 0 0.99858067687893115 1 0.0014079156805756174 2 1.1407440493179787e-05
		3 0 0.99969267682992513 1 0.0003050111479353886 2 2.3120221395391242e-06
		3 0 0.99858067687893115 1 0.0014079156805756174 2 1.1407440493179787e-05
		3 0 0.99260589329323345 1 0.0073236689539076553 2 7.0437752858970671e-05
		3 0 0.98065189716683776 1 0.019120609386055212 2 0.00022749344710709028
		3 0 0.98954960423752192 1 0.010202700808311631 2 0.00024769495416637494
		3 0 0.98612493504018528 1 0.013518115372924343 2 0.00035694958689031674
		3 0 0.98484592370722257 1 0.014752707018967656 2 0.000401369273809631
		3 0 0.98612493504018528 1 0.013518115372924343 2 0.00035694958689031663
		3 0 0.98954960423752192 1 0.010202700808311631 2 0.00024769495416637484
		3 0 0.99389424925386538 1 0.0059771518466935078 2 0.00012859889944108065
		3 0 0.99748016246506654 1 0.0024730485696740044 2 4.6788965259499697e-05
		3 0 0.99927916351230239 1 0.00070869984340548805 2 1.2136644292152833e-05
		3 0 0.99968995984944131 1 0.00030501028665124087 2 5.0298639075004791e-06
		3 0 0.99927916351230239 1 0.00070869984340548805 2 1.2136644292152833e-05
		3 0 0.99748016246506654 1 0.0024730485696740044 2 4.6788965259499697e-05
		3 0 0.99389424925386538 1 0.0059771518466935078 2 0.00012859889944108065
		3 0 0.99626159392132208 1 0.0036051993616777224 2 0.00013320671700025634
		3 0 0.99513417019740957 1 0.0046825254315887256 2 0.00018330437100169943
		3 0 0.99470839449383175 1 0.0050882443244660638 2 0.00020336118170225878
		3 0 0.99513417019740957 1 0.0046825254315887256 2 0.00018330437100169938
		3 0 0.99626159392132208 1 0.0036051993616777224 2 0.00013320671700025631
		3 0 0.99767452945228075 1 0.0022488986241854391 2 7.65719235338469e-05
		3 0 0.99885666242767279 1 0.0011086724263976509 2 3.466514592948797e-05
		3 0 0.99950693185578798 1 0.00047902957336764537 2 1.4038570844378781e-05
		3 0 0.99968626626345414 1 0.00030500914032816821 2 8.7245962177370936e-06
		3 0 0.99950693185578798 1 0.00047902957336764537 2 1.4038570844378781e-05
		3 0 0.99885666242767279 1 0.0011086724263976509 2 3.466514592948797e-05;
	setAttr ".wl[167:203].w"
		3 0 0.99767452945228075 1 0.0022488986241854391 2 7.65719235338469e-05
		3 0 0.99851467644536951 1 0.0014120658626040181 2 7.3257692026521421e-05
		3 0 0.99817357415005226 1 0.0017326945428450041 2 9.3731307102777495e-05
		3 0 0.99804650108291537 1 0.0018518010618420887 2 0.00010169785524249722
		3 0 0.99817357415005226 1 0.0017326945428450041 2 9.3731307102777454e-05
		3 0 0.99851467644536951 1 0.0014120658626040181 2 7.3257692026521394e-05
		3 0 0.99895689214304439 1 0.00099445160993781936 2 4.8656247017785685e-05
		3 0 0.999353990716079 1 0.0006175630314445476 2 2.844625247646816e-05
		3 0 0.99960235089863159 1 0.00038088295789947109 2 1.6766143468913892e-05
		3 0 0.99968179059961682 1 0.00030500776185345721 2 1.3201638529655129e-05
		3 0 0.99960235089863159 1 0.00038088295789947109 2 1.6766143468913899e-05
		3 0 0.999353990716079 1 0.0006175630314445476 2 2.8446252476468174e-05
		3 0 0.99895689214304439 1 0.00099445160993781936 2 4.8656247017785685e-05
		3 0 0.99935315664256841 1 0.0006053752294844589 2 4.1468127947183769e-05
		3 0 0.99927885158866825 1 0.00067353345841060649 2 4.7614952921206382e-05
		3 0 0.9992526017371397 1 0.00069752122813150077 2 4.9877034728861853e-05
		3 0 0.99927885158866825 1 0.00067353345841060649 2 4.7614952921206361e-05
		3 0 0.99935315664256841 1 0.0006053752294844589 2 4.1468127947183755e-05
		3 0 0.99945940768773467 1 0.00050733250987018165 2 3.3259802395101861e-05
		3 0 0.99956848974787382 1 0.00040605809719634396 2 2.5452154929908671e-05
		3 0 0.9996480551900907 1 0.00033183063260699204 2 2.0114177302264116e-05
		3 0 0.99967673352587538 1 0.00030500620968155958 2 1.82602644430785e-05
		3 0 0.9996480551900907 1 0.00033183063260699204 2 2.0114177302264116e-05
		3 0 0.99956848974787382 1 0.00040605809719634396 2 2.5452154929908671e-05
		3 0 0.99945940768773467 1 0.00050733250987018165 2 3.3259802395101861e-05
		3 0 0.9996906593786844 1 0.00028476651367748801 2 2.4574107638172354e-05
		3 0 0.99969756573735091 1 0.00027785998524080071 2 2.4574277408290409e-05
		3 0 0.99970003089953896 1 0.00027539475822329891 2 2.4574342237799321e-05
		3 0 0.99969756573735091 1 0.00027785998524080071 2 2.4574277408290409e-05
		3 0 0.9996906593786844 1 0.00028476651367748801 2 2.4574107638172354e-05
		3 0 0.99968080115455282 1 0.00029462497590944321 2 2.4573869537669458e-05
		3 0 0.99967329335119093 1 0.0003023471167784586 2 2.4359532030584368e-05
		3 0 0.99967125522234213 1 0.0003048107802115575 2 2.3933997446292878e-05
		3 0 0.99967127279809975 1 0.00030500453666149134 2 2.3722665238788562e-05
		3 0 0.99967125522234213 1 0.0003048107802115575 2 2.3933997446292878e-05
		3 0 0.99967329335119093 1 0.0003023471167784586 2 2.4359532030584368e-05
		3 0 0.99968080115455282 1 0.00029462497590944321 2 2.4573869537669458e-05;
	setAttr -s 3 ".pm";
	setAttr ".pm[0]" -type "matrix" 0 1 -0 -0 -0.99122790068263478 0 0.13216372009101804 0
		 0.13216372009101804 -0 0.99122790068263478 -0 9.41666505648503 -1 -1.2555553408646714 1;
	setAttr ".pm[1]" -type "matrix" 0 1 0 -0 -0.98893635286829784 0 -0.14834045293024464 0
		 -0.14834045293024464 -0 0.98893635286829784 -0 5.0336860360996356 -1 0.1483404529302445 1;
	setAttr ".pm[2]" -type "matrix" -1.2246467991473532e-16 -0 1 -0 0.98893635286829784 -0.14834045293024464 1.2110977391006183e-16 -0
		 0.14834045293024464 0.98893635286829784 1.8166466086509273e-17 -0 -0.98893635286829806 0.14834045293024481 -1.0000000000000007 1;
	setAttr ".gm" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 1 5 0 1;
	setAttr -s 3 ".ma";
	setAttr -s 3 ".dpf[0:2]"  4 4 4;
	setAttr -s 3 ".lw";
	setAttr -s 3 ".lw";
	setAttr ".mi" 4;
	setAttr ".bm" 1;
	setAttr ".ucm" yes;
	setAttr -s 3 ".ifcl";
	setAttr -s 3 ".ifcl";
createNode dagPose -n "bindPose2";
	rename -uid "B190CEBE-4581-F093-B348-04888EE1F934";
	setAttr -s 6 ".wm";
	setAttr ".wm[0]" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1;
	setAttr ".wm[1]" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1;
	setAttr ".wm[2]" -type "matrix" 0 0.98893635286829751 0.14834045293024478 0 0 -0.14834045293024478 0.98893635286829751 0
		 1 0 0 0 0 10 0 1;
	setAttr ".wm[3]" -type "matrix" 0 -0.99122790068263456 0.13216372009101801 0 1 0 0 0
		 0 0.13216372009101801 0.99122790068263456 0 1 9.5 -8.3266726846886741e-17 1;
	setAttr ".wm[4]" -type "matrix" 0 -0.9889363528682974 -0.14834045293024459 0 1 0 0 0
		 0 -0.14834045293024459 0.9889363528682974 0 1 4.9999999999999991 0.59999999999999987 1;
	setAttr ".wm[5]" -type "matrix" -1.2246467991473532e-16 0.9889363528682974 0.14834045293024459 0
		 0 -0.14834045293024459 0.9889363528682974 0 1 1.2110977391006178e-16 1.8166466086509264e-17 0
		 1.0000000000000004 1.0000000000000004 -1.1102230246251565e-16 1;
	setAttr -s 6 ".xm";
	setAttr ".xm[0]" -type "matrix" "xform" 1 1 1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 1 0 0 0 1 1 1 1 yes;
	setAttr ".xm[1]" -type "matrix" "xform" 1 1 1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 1 0 0 0 1 1 1 1 yes;
	setAttr ".xm[2]" -type "matrix" "xform" 1 1 1 0 -0 0 0 0 10 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 0 1 0.53580324115533418 0.46142701131104019 0.53580324115533418 0.46142701131104019 1
		 1 1 yes;
	setAttr ".xm[3]" -type "matrix" "xform" 1 1 1 -2.4278081515930777e-16 -9.0101862769465862e-33
		 3.2370775354574524e-17 0 -0.49446817643414853 0.07417022646512228 1 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0.099176510748341967 0.70011714713738016 0.70011714713738016 0.099176510748341967 1
		 1 1 yes;
	setAttr ".xm[4]" -type "matrix" "xform" 1 1 1 -1.410163402463103e-31 1.2701622747728685e-15
		 4.8775063567547373e-31 0 4.539823785126468 1.3439013785139695e-32 -4.4408920985006262e-16 0
		 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0 0.14025676656914615 0 0.99011516473164274 1
		 1 1 yes;
	setAttr ".xm[5]" -type "matrix" "xform" 1 1 1 0 0 0 0 4.0447496832313359 4.4905742271687375e-16
		 -3.4300333312116924e-16 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 4.329780281177467e-17 -0.70710678118654757 -0.70710678118654757 4.329780281177467e-17 1
		 1 1 yes;
	setAttr -s 6 ".m";
	setAttr -s 6 ".p";
	setAttr -s 6 ".g[0:5]" yes yes yes no no no;
	setAttr ".bp" yes;
createNode skinCluster -n "skinCluster3";
	rename -uid "826B8FE3-4905-085F-0977-8F9D7733B6A0";
	setAttr -s 204 ".wl";
	setAttr ".wl[0:166].w"
		3 0 0.99911688398814313 1 0.00081875667917462671 2 6.4359332682284632e-05
		3 0 0.99908517329911717 1 0.00085046941088324905 2 6.4357289999573584e-05
		3 0 0.99907310445883912 1 0.00086253902406629101 2 6.4356517094597682e-05
		3 0 0.99908517329911728 1 0.00085046941088322899 2 6.4357289999571944e-05
		3 0 0.99911688398814313 1 0.00081875667917459419 2 6.4359332682281813e-05
		3 0 0.99915741353610243 1 0.00077822451593058395 2 6.4361947967019691e-05
		3 0 0.99919500714312515 1 0.00074062849179422959 2 6.4364365080595077e-05
		3 0 0.99922082724853034 1 0.00071480672315554056 2 6.4366028314177595e-05
		3 0 0.99922994141166022 1 0.00070569196840095994 2 6.436661993891448e-05
		3 0 0.99922082724853023 1 0.00071480672315555769 2 6.4366028314179235e-05
		3 0 0.99919500714312515 1 0.00074062849179425952 2 6.436436508059791e-05
		3 0 0.99915741353610243 1 0.00077822451593062005 2 6.436194796702297e-05
		3 0 0.99932302717904165 1 0.00063786327990188174 2 3.9109541056489082e-05
		3 0 0.99936673357201511 1 0.00059834826618015459 2 3.491816180482741e-05
		3 0 0.99938646388348007 1 0.0005802890613740327 2 3.324705514584409e-05
		3 0 0.99936673357201511 1 0.00059834826618013291 2 3.4918161804826041e-05
		3 0 0.99932302717904165 1 0.00063786327990184325 2 3.9109541056486548e-05
		3 0 0.99928794131012588 1 0.00066830539324126443 2 4.3753296632905575e-05
		3 0 0.99928074427021973 1 0.00067235184508147947 2 4.6903884698759992e-05
		3 0 0.9992920584907371 1 0.00065978437905417592 2 4.8157130208743229e-05
		3 0 0.99929945506718743 1 0.00065216166026881343 2 4.8383272543723756e-05
		3 0 0.9992920584907371 1 0.00065978437905419652 2 4.8157130208744862e-05
		3 0 0.99928074427021973 1 0.00067235184508151568 2 4.6903884698762757e-05
		3 0 0.99928794131012588 1 0.0006683053932413079 2 4.3753296632908672e-05
		3 0 0.99908447613555496 1 0.00087585933369896342 2 3.9664530746066181e-05
		3 0 0.99939023932179893 1 0.00058497838150602013 2 2.4782296695053445e-05
		3 0 0.99949524247465416 1 0.00048472886039654863 2 2.0028664949374729e-05
		3 0 0.99939023932179905 1 0.00058497838150597492 2 2.4782296695051415e-05
		3 0 0.99908447613555507 1 0.00087585933369887104 2 3.9664530746061756e-05
		3 0 0.99865047119355899 1 0.001285957090899355 2 6.3571715541543245e-05
		3 0 0.99823074222410735 1 0.0016789853473287305 2 9.0272428563991592e-05
		3 0 0.99794694027788866 1 0.0019422511106552951 2 0.00011080861145609398
		3 0 0.99784956857864882 1 0.0020320087848784188 2 0.00011842263647274217
		3 0 0.99794694027788855 1 0.0019422511106553615 2 0.00011080861145609821
		3 0 0.99823074222410724 1 0.0016789853473288458 2 9.0272428563998328e-05
		3 0 0.99865047119355899 1 0.0012859570908994762 2 6.3571715541549723e-05
		3 0 0.99847350189340112 1 0.0014805348585382881 2 4.5963248060615994e-05
		3 0 0.99936915037488094 1 0.00061352463860665795 2 1.7324986512369324e-05
		3 0 0.99961855335810379 1 0.00037132997583882792 2 1.0116666057385904e-05
		3 0 0.99936915037488105 1 0.00061352463860659128 2 1.7324986512367342e-05
		3 0 0.99847350189340123 1 0.0014805348585381233 2 4.5963248060610437e-05
		3 0 0.99693055058090974 1 0.0029653830865140674 2 0.00010406633257616045
		3 0 0.99522965076930603 1 0.0045895640519753936 2 0.00018078517871860777
		3 0 0.99397328329726864 1 0.0057799519711055555 2 0.00024676473162581046
		3 0 0.99352050440944528 1 0.0062067978651393707 2 0.0002726977254153565
		3 0 0.99397328329726853 1 0.0057799519711056995 2 0.00024676473162581783
		3 0 0.99522965076930581 1 0.0045895640519756347 2 0.00018078517871861877
		3 0 0.99693055058090951 1 0.0029653830865143133 2 0.00010406633257617015
		3 0 0.99665196102577924 1 0.0032850953331193672 2 6.2943641101324409e-05
		3 0 0.99921939292559359 1 0.00076787376558115541 2 1.2733308825229266e-05
		3 0 0.99975624917099393 1 0.00023998650905153958 2 3.764319954546467e-06
		3 0 0.99921939292559381 1 0.00076787376558100058 2 1.2733308825226596e-05
		3 0 0.99665196102577991 1 0.0032850953331188737 2 6.2943641101314136e-05
		3 0 0.99165378619136257 1 0.0081587058211691731 2 0.00018750798746833779
		3 0 0.9860308297528444 1 0.013599903838562853 2 0.00036926640859282422
		3 0 0.98190928472833361 1 0.017556562206835841 2 0.0005341530648305797
		3 0 0.98043481431887969 1 0.018964594489161771 2 0.00060059119195858231
		3 0 0.98190928472833316 1 0.017556562206836275 2 0.00053415306483059629
		3 0 0.98603082975284362 1 0.013599903838563599 2 0.00036926640859284872
		3 0 0.9916537861913618 1 0.0081587058211699433 2 0.00018750798746835817
		3 0 0.98982707826328176 1 0.010070534333753094 2 0.00010238740296523427
		3 0 0.99855758013309281 1 0.0014310237224382058 2 1.1396144469007225e-05
		3 0 0.9998970217466604 1 0.00010223964101147084 2 7.3861232809102454e-07
		3 0 0.99855758013309315 1 0.0014310237224378452 2 1.1396144469004184e-05
		3 0 0.98982707826328298 1 0.010070534333751796 2 0.00010238740296521875
		3 0 0.97317846198410218 1 0.026461365293083062 2 0.0003601727228146956
		3 0 0.95635285319267249 1 0.042894054055991199 2 0.00075309275133622557
		3 0 0.94512294027797006 1 0.053760796772696968 2 0.0011162629493329361
		3 0 0.9413010825851964 1 0.057435095206688602 2 0.0012638222081150523
		3 0 0.94512294027796917 1 0.05376079677269785 2 0.0011162629493329649
		3 0 0.95635285319267105 1 0.042894054055992815 2 0.00075309275133626688
		3 0 0.97317846198410041 1 0.026461365293084859 2 0.0003601727228147285
		3 0 0.95642708301168544 1 0.043383092561993582 2 0.0001898244263210291
		3 0 0.99438299228253924 1 0.0056018829132352078 2 1.5124804225637196e-05
		3 0 0.9999921344649636 1 7.8483684988282974e-06 2 1.7166537505540506e-08
		3 0 0.99438299228254101 1 0.0056018829132334167 2 1.5124804225631883e-05
		3 0 0.95642708301169066 1 0.043383092561988343 2 0.00018982442632099793
		3 0 0.90414373609712517 1 0.095160173118878047 2 0.0006960907839968528
		3 0 0.86562492618718767 1 0.13291231124022163 2 0.0014627625725906702
		3 0 0.84473830863159693 1 0.15309036055900366 2 0.0021713308093992988
		3 0 0.83829409375905539 1 0.1592460111396849 2 0.0024598951012597355
		3 0 0.84473830863159516 1 0.15309036055900546 2 0.0021713308093993539
		3 0 0.86562492618718423 1 0.13291231124022507 2 0.0014627625725907481
		3 0 0.90414373609711984 1 0.095160173118883237 2 0.00069609078399691764
		3 0 0.78536581324240262 1 0.21429486566961981 2 0.00033932108797754036
		3 0 0.93749076137674392 1 0.062478891475829627 2 3.0347147426548989e-05
		3 0 0.9999463113956244 1 5.3675640739715615e-05 2 1.296363578591875e-08
		3 0 0.93749076137675613 1 0.062478891475817373 2 3.0347147426540186e-05
		3 0 0.78536581324241173 1 0.21429486566961087 2 0.00033932108797749564
		3 0 0.70760105710605936 1 0.29120453436081484 2 0.0011944085331258348
		3 0 0.67513613011504703 1 0.32235080154483781 2 0.0025130683401151728
		3 0 0.66195832792401987 1 0.33428222749360414 2 0.0037594445823760044
		3 0 0.65837463052790568 1 0.33735220000821037 2 0.0042731694638841128
		3 0 0.66195832792401899 1 0.33428222749360492 2 0.0037594445823760864
		3 0 0.67513613011504503 1 0.32235080154483964 2 0.0025130683401152903
		3 0 0.70760105710605525 1 0.29120453436081878 2 0.0011944085331259278
		3 0 0.49974058181653952 1 0.4997405818165383 2 0.00051883636692221739
		3 0 0.4999760945810629 1 0.49997609458106201 2 4.7810837875118467e-05
		3 0 0.49999943745576986 1 0.49999943745576053 2 1.1250884696585662e-06
		3 0 0.49997609458106346 1 0.49997609458106146 2 4.7810837875105504e-05
		3 0 0.49974058181653963 1 0.49974058181653824 2 0.00051883636692214344
		3 0 0.4990265081188493 1 0.4990265081188488 2 0.0019469837623017363
		3 0 0.49788270183080047 1 0.49788270183079963 2 0.004234596338400007
		3 0 0.49678849324570878 1 0.49678849324570795 2 0.0064230135085833603
		3 0 0.49633618736826418 1 0.49633618736826263 2 0.0073276252634731634
		3 0 0.49678849324570878 1 0.49678849324570779 2 0.0064230135085835078
		3 0 0.49788270183080052 1 0.49788270183079936 2 0.0042345963384002195
		3 0 0.49902650811884958 1 0.49902650811884858 2 0.0019469837623019017
		3 0 0.21415386661643826 1 0.7848490680757646 2 0.00099706530779720688
		3 0 0.062475212685441942 1 0.93743556142167095 2 8.922589288697562e-05
		3 0 5.3675639389564051e-05 1 0.99994628624302262 2 3.8117587850122813e-08
		3 0 0.062475212685429701 1 0.93743556142168338 2 8.9225892886949707e-05
		3 0 0.21415386661642921 1 0.78484906807577381 2 0.00099706530779707504
		3 0 0.29053120878222838 1 0.70596493597823662 2 0.0035038552395350942
		3 0 0.32078657407740768 1 0.67185998973034688 2 0.0073534361922454657
		3 0 0.33186142207609376 1 0.65716455734751977 2 0.010974020576386303
		3 0 0.33457806871919604 1 0.65296065171763751 2 0.012461279563166521
		3 0 0.33186142207609437 1 0.65716455734751911 2 0.010974020576386535
		3 0 0.32078657407740951 1 0.67185998973034466 2 0.0073534361922458023
		3 0 0.2905312087822326 1 0.70596493597823207 2 0.0035038552395353691
		3 0 0.043317529880010856 1 0.95498168294959362 2 0.0017007871703955959
		3 0 0.0056012074334605933 1 0.99426308874121683 2 0.00013570382532263596
		3 0 7.8483674245839103e-06 1 0.99999199759121515 2 1.5404136020910068e-07
		3 0 0.0056012074334591856 1 0.99426308874121827 2 0.00013570382532259771
		3 0 0.043317529880007061 1 0.95498168294959762 2 0.0017007871703953717
		3 0 0.094634932516794168 1 0.89915327648829069 2 0.0062117909949151208
		3 0 0.1313800103193847 1 0.85564543023891493 2 0.012974559441700406
		3 0 0.15048504538098759 1 0.83036242285476214 2 0.019152531764250257
		3 0 0.15618270460977349 1 0.82216840399752911 2 0.021648891392697506
		3 0 0.15048504538098859 1 0.83036242285476081 2 0.019152531764250653
		3 0 0.13138001031938676 1 0.85564543023891226 2 0.012974559441700973
		3 0 0.094634932516797651 1 0.89915327648828669 2 0.00621179099491559
		3 0 0.010041021964021447 1 0.98692632426792792 2 0.0030326537680507057
		3 0 0.0014305557261970645 1 0.99823101587930563 2 0.0003384283944973039
		3 0 0.00010223747327593948 1 0.99987582143453735 2 2.1941092186701085e-05
		3 0 0.0014305557261967063 1 0.99823101587930618 2 0.00033842839449721408
		3 0 0.010041021964020532 1 0.98692632426792914 2 0.0030326537680503583
		3 0 0.026190573521242776 1 0.96321946262336877 2 0.010589963855388433
		3 0 0.041986366465089443 1 0.93611532525385943 2 0.021898308281051149
		3 0 0.052091576502852864 1 0.91577779541195603 2 0.032130628085190981
		3 0 0.05542430896155108 1 0.90834640108629139 2 0.036229289952157594
		3 0 0.05209157650285335 1 0.91577779541195514 2 0.03213062808519157
		3 0 0.041986366465090331 1 0.93611532525385766 2 0.021898308281051999
		3 0 0.026190573521243959 1 0.96321946262336688 2 0.010589963855389151
		3 0 0.0032620345894655697 1 0.9896556540530399 2 0.0070823113574945036
		3 0 0.00076677717797041115 1 0.99779242451516958 2 0.0014407983068600119
		3 0 0.00023988508927159707 1 0.99933374600951663 2 0.00042636890121174563
		3 0 0.00076677717797029742 1 0.99779242451517003 2 0.0014407983068597859
		3 0 0.0032620345894652197 1 0.98965565405304123 2 0.0070823113574936458
		3 0 0.0079904295881910014 1 0.97120057127999637 2 0.020808999131812694
		3 0 0.013058326827606211 1 0.94676499112429235 2 0.0401766820481015
		3 0 0.016562908166286642 1 0.9263358691171949 2 0.057101222716518428
		3 0 0.017766182984574389 1 0.91847913360820843 2 0.063754683407217141
		3 0 0.016562908166286798 1 0.9263358691171939 2 0.057101222716519309
		3 0 0.01305832682760669 1 0.94676499112428991 2 0.04017668204810345
		3 0 0.0079904295881915114 1 0.97120057127999415 2 0.020808999131814346
		3 0 0.0014445213392681475 1 0.97418596520099299 2 0.024369513459738843
		3 0 0.00060781282984590011 1 0.99006519563674034 2 0.0093269915334137539
		3 0 0.00036930345224916376 1 0.99416316135946892 2 0.0054675351882819663
		3 0 0.00060781282984585816 1 0.990065195636741 2 0.0093269915334130583
		3 0 0.0014445213392680486 1 0.97418596520099499 2 0.024369513459736938
		3 0 0.0028069396661591531 1 0.94366354200830338 2 0.053529518325537491
		3 0 0.0041797008638578721 1 0.90635236461444935 2 0.089467934521692827
		3 0 0.0050976397920800475 1 0.87663665485984654 2 0.11826570534807344
		3 0 0.0054070184075113558 1 0.86550001664363663 2 0.12909296494885206
		3 0 0.00509763979208011 1 0.87663665485984443 2 0.1182657053480755
		2 0 0.0041797008638579927 1 0.9063523646144459;
	setAttr ".wl[166:203].w"
		1 2 0.089467934521696185
		3 0 0.0028069396661592871 1 0.94366354200830016 2 0.053529518325540579
		3 0 0.00076742658292115555 1 0.8753962606441047 2 0.12383631277297423
		3 0 0.00053752556521998547 1 0.91832077945135571 2 0.081141694983424231
		3 0 0.00045244821719696711 1 0.9329335995891701 2 0.066613952193632961
		3 0 0.00053752556521997376 1 0.91832077945135782 2 0.081141694983422136
		3 0 0.00076742658292113604 1 0.87539626064410858 2 0.12383631277297025
		3 0 0.0010485140335159228 1 0.81425658836827086 2 0.18469489759821328
		3 0 0.0012704468814424691 1 0.75533662961162007 2 0.2433929235069375
		3 0 0.0013925690465598664 1 0.7155151110564778 2 0.28309231989696237
		3 0 0.0014291321899405822 1 0.70179762498388254 2 0.2967732428261769
		3 0 0.0013925690465598755 1 0.71551511105647514 2 0.28309231989696504
		3 0 0.0012704468814424841 1 0.75533662961161563 2 0.24339292350694197
		3 0 0.0010485140335159441 1 0.81425658836826564 2 0.18469489759821842
		3 0 0.00035319443127111824 1 0.55334009553730368 2 0.44630671003142519
		3 0 0.00034795661367760826 1 0.58116031096023879 2 0.41849173242608362
		3 0 0.00034435104416503069 1 0.5930488704160749 2 0.40660677853976002
		3 0 0.00034795661367760929 1 0.58116031096023857 2 0.41849173242608378
		3 0 0.00035319443127111976 1 0.55334009553730368 2 0.44630671003142519
		3 0 0.00035142829832415958 1 0.52547542531005464 2 0.47417314639162134
		3 0 0.0003418833193069971 1 0.50812297202702861 2 0.49153514465366444
		3 0 0.00033114402137052033 1 0.50154202081384558 2 0.49812683516478395
		3 0 0.00032655438613769046 1 0.50037535169222269 2 0.49929809392163971
		3 0 0.00033114402137051919 1 0.50154202081384591 2 0.49812683516478357
		3 0 0.00034188331930699585 1 0.50812297202702827 2 0.49153514465366477
		3 0 0.00035142829832415757 1 0.52547542531005453 2 0.47417314639162134
		3 0 0.00040957236944823392 1 0.49979521381527586 2 0.49979521381527586
		3 0 0.00042544299892841172 1 0.49978727850053578 2 0.49978727850053578
		3 0 0.00043148336642067958 1 0.49978425831678974 2 0.49978425831678963
		3 0 0.00042544299892841253 1 0.49978727850053578 2 0.49978727850053578
		3 0 0.00040957236944823554 1 0.49979521381527586 2 0.49979521381527586
		3 0 0.00038928879039040455 1 0.49980535560480488 2 0.49980535560480477
		3 0 0.00037047528357879336 1 0.4998147623582106 2 0.4998147623582106
		3 0 0.00035755416698063906 1 0.49982122291650971 2 0.49982122291650971
		3 0 0.00035299325743666239 1 0.49982350337128162 2 0.49982350337128162
		3 0 0.0003575541669806383 1 0.49982122291650971 2 0.49982122291650971
		3 0 0.00037047528357879211 1 0.4998147623582106 2 0.4998147623582106
		3 0 0.00038928879039040265 1 0.49980535560480488 2 0.49980535560480477;
	setAttr -s 3 ".pm";
	setAttr ".pm[0]" -type "matrix" 0.98058067569092022 -9.5258033819740484e-18 0.19611613513818424 -0
		 3.5272689094407584e-15 1 -1.7636344547203758e-14 0 -0.19611613513818438 1.7890819580408009e-14 0.98058067569092 -0
		 -1.4708710135364347 -15.500000000000005 -0.29417420270700273 1;
	setAttr ".pm[1]" -type "matrix" 0.98058067569092033 -9.5258033819744428e-18 -0.19611613513818377 -0
		 -3.5272689094407426e-15 1 -1.7636344547203761e-14 0 0.19611613513818352 1.7890819580408012e-14 0.98058067569092011 -0
		 -3.824264635194536 -15.500000000000002 1.2747548783984688 1;
	setAttr ".pm[2]" -type "matrix" 2.8327046908460416e-16 4.1884316273002187e-16 1 -0
		 0.99503719020998882 0.099503719021000678 -2.8308275722567283e-16 0 -0.099503719021000553 0.9950371902099886 -5.2957188973680514e-16 -0
		 -15.423076448254831 -1.5423076448255126 -6.4999999999999956 1;
	setAttr ".gm" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 4 15.5 0 1;
	setAttr -s 3 ".ma";
	setAttr -s 3 ".dpf[0:2]"  4 4 4;
	setAttr -s 3 ".lw";
	setAttr -s 3 ".lw";
	setAttr ".mi" 4;
	setAttr ".bm" 1;
	setAttr ".ucm" yes;
	setAttr -s 3 ".ifcl";
	setAttr -s 3 ".ifcl";
createNode dagPose -n "bindPose3";
	rename -uid "5F134ED3-4C02-25B4-AEED-C98802B58B19";
	setAttr -s 8 ".wm";
	setAttr ".wm[0]" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1;
	setAttr ".wm[1]" -type "matrix" 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1;
	setAttr ".wm[2]" -type "matrix" 0 0.98893635286829751 0.14834045293024478 0 0 -0.14834045293024478 0.98893635286829751 0
		 1 0 0 0 0 10 0 1;
	setAttr ".wm[3]" -type "matrix" 0 0.99875233887784476 -0.04993761694389201 0 0 0.04993761694389201 0.99875233887784476 0
		 1 0 0 0 3.6977854932234928e-32 12 0.29999999999999999 1;
	setAttr ".wm[4]" -type "matrix" 0 0.99503719020998915 -0.099503719021000428 0 0 0.099503719021000428 0.99503719020998915 0
		 1 0 0 0 4.4373425918681915e-32 14 0.19999999999999979 1;
	setAttr ".wm[5]" -type "matrix" 0.98058067569092 3.5180192092809648e-15 -0.19611613513818424 0
		 0 1 1.7985612998927536e-14 0 0.19611613513818438 -1.7541523789077473e-14 0.98058067569092022 0
		 1.4999999999999998 15.500000000000004 -1.9428902930940239e-16 1;
	setAttr ".wm[6]" -type "matrix" 0.98058067569092011 -3.4993375718473665e-15 0.19611613513818377 0
		 0 1 1.7985612998927536e-14 0 -0.19611613513818352 -1.7545260116564195e-14 0.98058067569092033 0
		 4.0000000000000009 15.500000000000011 -0.50000000000000011 1;
	setAttr ".wm[7]" -type "matrix" 2.2898349882893854e-16 0.99503719020998904 -0.099503719021000719 0
		 5.5511151231257827e-16 0.099503719021000595 0.99503719020998926 0 1 -3.2354110400556542e-16 -3.8857805861880479e-16 0
		 6.5 15.500000000000002 -7.2164496600635175e-16 1;
	setAttr -s 8 ".xm";
	setAttr ".xm[0]" -type "matrix" "xform" 1 1 1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 1 0 0 0 1 1 1 1 yes;
	setAttr ".xm[1]" -type "matrix" "xform" 1 1 1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 1 0 0 0 1 1 1 1 yes;
	setAttr ".xm[2]" -type "matrix" "xform" 1 1 1 0 -0 0 0 0 10 0 0 0 0 0 0 0 0
		 0 0 0 0 0 0 0 0 0 0 0 1 0.53580324115533418 0.46142701131104019 0.53580324115533418 0.46142701131104019 1
		 1 1 yes;
	setAttr ".xm[3]" -type "matrix" "xform" 1 1 1 0 0 0 0 2.0223748416156684 -3.3306690738754696e-16
		 3.6977854932234928e-32 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0 0 -0.099260448536102081 0.99506148722398646 1
		 1 1 yes;
	setAttr ".xm[4]" -type "matrix" "xform" 1 1 1 0 0 -1.110223024625156e-16 0 2.0024984394500791
		 -6.3837823915946501e-16 7.3955709864469854e-33 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 
		0 0 -0.024852569307531363 0.9996911271982033 1 1 1 yes;
	setAttr ".xm[5]" -type "matrix" "xform" 1 1 1 -1.7763568394002508e-14 -5.5511151231289887e-17
		 -3.6082248300317588e-15 0 1.512456529119186 -0.049751859510496876 1.4999999999999998 0
		 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 -0.42540992896472091 -0.47007268030501309 -0.51891669160639076 0.57339648999742765 1
		 1 1 yes;
	setAttr ".xm[6]" -type "matrix" "xform" 1 1 1 0 1.1102230246251565e-16 0 0 2.5495097567963936
		 -1.3699599258129394e-15 8.3266726846886741e-16 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 
		0 -0.19611613513818396 0 0.98058067569092022 1 1 1 yes;
	setAttr ".xm[7]" -type "matrix" "xform" 1 1 1 3.3306690738754795e-16 -1.1102230246251266e-16
		 -1.7985612998927536e-14 0 2.5495097567963918 6.8695049648681502e-16 1.6653345369377348e-16 0
		 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0.51891669160639065 0.57339648999742754 0.42540992896472074 0.47007268030501326 1
		 1 1 yes;
	setAttr -s 8 ".m";
	setAttr -s 8 ".p";
	setAttr -s 8 ".g[0:7]" yes yes yes yes yes no no no;
	setAttr ".bp" yes;
createNode animCurveTL -n "cog_ctrl_translateY";
	rename -uid "014ED4F0-4164-0FCE-4760-7F96DDD19F79";
	setAttr ".tan" 18;
	setAttr ".wgt" no;
	setAttr -s 3 ".ktv[0:2]"  1 0 12 -0.8 24 0;
createNode script -n "uiConfigurationScriptNode";
	rename -uid "C5218A42-4CD6-01A7-3042-D6B016A1D39F";
	setAttr ".b" -type "string" "// Maya Mel UI Configuration File.\n// No UI generated in batch mode.\n";
	setAttr ".st" 3;
createNode script -n "sceneConfigurationScriptNode";
	rename -uid "2E7BF9B6-4424-EDB6-4AAE-DEBEACFCC33A";
	setAttr ".b" -type "string" "playbackOptions -min 1 -max 120 -ast 1 -aet 200 ";
	setAttr ".st" 6;
select -ne :time1;
	setAttr ".o" 1;
	setAttr ".unw" 1;
select -ne :hardwareRenderingGlobals;
	setAttr ".otfna" -type "stringArray" 22 "NURBS Curves" "NURBS Surfaces" "Polygons" "Subdiv Surface" "Particles" "Particle Instance" "Fluids" "Strokes" "Image Planes" "UI" "Lights" "Cameras" "Locators" "Joints" "IK Handles" "Deformers" "Motion Trails" "Components" "Hair Systems" "Follicles" "Misc. UI" "Ornaments"  ;
	setAttr ".otfva" -type "Int32Array" 22 0 1 1 1 1 1
		 1 1 1 0 0 0 0 0 0 0 0 0
		 0 0 0 0 ;
	setAttr ".fprt" yes;
	setAttr ".rtfm" 1;
select -ne :renderPartition;
	setAttr -s 2 ".st";
select -ne :renderGlobalsList1;
select -ne :defaultShaderList1;
	setAttr -s 5 ".s";
select -ne :postProcessList1;
	setAttr -s 2 ".p";
select -ne :defaultRenderingList1;
select -ne :standardSurface1;
	setAttr ".bc" -type "float3" 0.40000001 0.40000001 0.40000001 ;
	setAttr ".sr" 0.5;
select -ne :initialShadingGroup;
	setAttr -s 3 ".dsm";
	setAttr ".ro" yes;
select -ne :initialParticleSE;
	setAttr ".ro" yes;
select -ne :defaultRenderGlobals;
	addAttr -ci true -h true -sn "dss" -ln "defaultSurfaceShader" -dt "string";
	setAttr ".dss" -type "string" "standardSurface1";
select -ne :defaultResolution;
	setAttr ".pa" 1;
select -ne :defaultColorMgtGlobals;
	setAttr ".cfe" yes;
	setAttr ".cfp" -type "string" "<MAYA_RESOURCES>/OCIO-configs/Maya2022-default/config.ocio";
	setAttr ".vtn" -type "string" "ACES 1.0 SDR-video (sRGB)";
	setAttr ".vn" -type "string" "ACES 1.0 SDR-video";
	setAttr ".dn" -type "string" "sRGB";
	setAttr ".wsn" -type "string" "ACEScg";
	setAttr ".otn" -type "string" "ACES 1.0 SDR-video (sRGB)";
	setAttr ".potn" -type "string" "ACES 1.0 SDR-video (sRGB)";
select -ne :hardwareRenderGlobals;
	setAttr ".ctrs" 256;
	setAttr ".btrs" 512;
select -ne :ikSystem;
	setAttr -s 4 ".sol";
connectAttr "root_jnt_parentConstraint1.ctx" "root_jnt.tx";
connectAttr "root_jnt_parentConstraint1.cty" "root_jnt.ty";
connectAttr "root_jnt_parentConstraint1.ctz" "root_jnt.tz";
connectAttr "root_jnt_parentConstraint1.crx" "root_jnt.rx";
connectAttr "root_jnt_parentConstraint1.cry" "root_jnt.ry";
connectAttr "root_jnt_parentConstraint1.crz" "root_jnt.rz";
connectAttr "root_jnt.s" "spine1_jnt.is";
connectAttr "spine1_jnt_orientConstraint1.crx" "spine1_jnt.rx";
connectAttr "spine1_jnt_orientConstraint1.cry" "spine1_jnt.ry";
connectAttr "spine1_jnt_orientConstraint1.crz" "spine1_jnt.rz";
connectAttr "spine1_jnt.s" "spine2_jnt.is";
connectAttr "spine2_jnt_orientConstraint1.crx" "spine2_jnt.rx";
connectAttr "spine2_jnt_orientConstraint1.cry" "spine2_jnt.ry";
connectAttr "spine2_jnt_orientConstraint1.crz" "spine2_jnt.rz";
connectAttr "spine2_jnt.s" "neck_jnt.is";
connectAttr "neck_jnt_aimConstraint1.crx" "neck_jnt.rx";
connectAttr "neck_jnt_aimConstraint1.cry" "neck_jnt.ry";
connectAttr "neck_jnt_aimConstraint1.crz" "neck_jnt.rz";
connectAttr "neck_jnt_scaleY.o" "neck_jnt.sy";
connectAttr "neck_jnt.pim" "neck_jnt_aimConstraint1.cpim";
connectAttr "neck_jnt.t" "neck_jnt_aimConstraint1.ct";
connectAttr "neck_jnt.rp" "neck_jnt_aimConstraint1.crp";
connectAttr "neck_jnt.rpt" "neck_jnt_aimConstraint1.crt";
connectAttr "neck_jnt.ro" "neck_jnt_aimConstraint1.cro";
connectAttr "neck_jnt.jo" "neck_jnt_aimConstraint1.cjo";
connectAttr "neck_jnt.is" "neck_jnt_aimConstraint1.is";
connectAttr "look_ctrl.t" "neck_jnt_aimConstraint1.tg[0].tt";
connectAttr "look_ctrl.rp" "neck_jnt_aimConstraint1.tg[0].trp";
connectAttr "look_ctrl.rpt" "neck_jnt_aimConstraint1.tg[0].trt";
connectAttr "look_ctrl.pm" "neck_jnt_aimConstraint1.tg[0].tpm";
connectAttr "neck_jnt_aimConstraint1.w0" "neck_jnt_aimConstraint1.tg[0].tw";
connectAttr "head_ctrl.wm" "neck_jnt_aimConstraint1.wum";
connectAttr "spine2_jnt.s" "L_shoulder_jnt.is";
connectAttr "L_shoulder_jnt_parentConstraint1.crx" "L_shoulder_jnt.rx";
connectAttr "L_shoulder_jnt_parentConstraint1.cry" "L_shoulder_jnt.ry";
connectAttr "L_shoulder_jnt_parentConstraint1.crz" "L_shoulder_jnt.rz";
connectAttr "L_shoulder_jnt_parentConstraint1.ctx" "L_shoulder_jnt.tx";
connectAttr "L_shoulder_jnt_parentConstraint1.cty" "L_shoulder_jnt.ty";
connectAttr "L_shoulder_jnt_parentConstraint1.ctz" "L_shoulder_jnt.tz";
connectAttr "L_shoulder_jnt.s" "L_elbow_jnt.is";
connectAttr "L_elbow_jnt_orientConstraint1.crx" "L_elbow_jnt.rx";
connectAttr "L_elbow_jnt_orientConstraint1.cry" "L_elbow_jnt.ry";
connectAttr "L_elbow_jnt_orientConstraint1.crz" "L_elbow_jnt.rz";
connectAttr "L_elbow_jnt.s" "L_wrist_jnt.is";
connectAttr "L_wrist_jnt_orientConstraint1.crx" "L_wrist_jnt.rx";
connectAttr "L_wrist_jnt_orientConstraint1.cry" "L_wrist_jnt.ry";
connectAttr "L_wrist_jnt_orientConstraint1.crz" "L_wrist_jnt.rz";
connectAttr "L_wrist_jnt.ro" "L_wrist_jnt_orientConstraint1.cro";
connectAttr "L_wrist_jnt.pim" "L_wrist_jnt_orientConstraint1.cpim";
connectAttr "L_wrist_jnt.jo" "L_wrist_jnt_orientConstraint1.cjo";
connectAttr "L_wrist_jnt.is" "L_wrist_jnt_orientConstraint1.is";
connectAttr "L_wrist_ctrl.r" "L_wrist_jnt_orientConstraint1.tg[0].tr";
connectAttr "L_wrist_ctrl.ro" "L_wrist_jnt_orientConstraint1.tg[0].tro";
connectAttr "L_wrist_ctrl.pm" "L_wrist_jnt_orientConstraint1.tg[0].tpm";
connectAttr "L_wrist_jnt_orientConstraint1.w0" "L_wrist_jnt_orientConstraint1.tg[0].tw"
		;
connectAttr "L_elbow_jnt.ro" "L_elbow_jnt_orientConstraint1.cro";
connectAttr "L_elbow_jnt.pim" "L_elbow_jnt_orientConstraint1.cpim";
connectAttr "L_elbow_jnt.jo" "L_elbow_jnt_orientConstraint1.cjo";
connectAttr "L_elbow_jnt.is" "L_elbow_jnt_orientConstraint1.is";
connectAttr "L_elbow_ctrl.r" "L_elbow_jnt_orientConstraint1.tg[0].tr";
connectAttr "L_elbow_ctrl.ro" "L_elbow_jnt_orientConstraint1.tg[0].tro";
connectAttr "L_elbow_ctrl.pm" "L_elbow_jnt_orientConstraint1.tg[0].tpm";
connectAttr "L_elbow_jnt_orientConstraint1.w0" "L_elbow_jnt_orientConstraint1.tg[0].tw"
		;
connectAttr "L_shoulder_jnt.ro" "L_shoulder_jnt_parentConstraint1.cro";
connectAttr "L_shoulder_jnt.pim" "L_shoulder_jnt_parentConstraint1.cpim";
connectAttr "L_shoulder_jnt.rp" "L_shoulder_jnt_parentConstraint1.crp";
connectAttr "L_shoulder_jnt.rpt" "L_shoulder_jnt_parentConstraint1.crt";
connectAttr "L_shoulder_jnt.jo" "L_shoulder_jnt_parentConstraint1.cjo";
connectAttr "L_shoulder_ctrl.t" "L_shoulder_jnt_parentConstraint1.tg[0].tt";
connectAttr "L_shoulder_ctrl.rp" "L_shoulder_jnt_parentConstraint1.tg[0].trp";
connectAttr "L_shoulder_ctrl.rpt" "L_shoulder_jnt_parentConstraint1.tg[0].trt";
connectAttr "L_shoulder_ctrl.r" "L_shoulder_jnt_parentConstraint1.tg[0].tr";
connectAttr "L_shoulder_ctrl.ro" "L_shoulder_jnt_parentConstraint1.tg[0].tro";
connectAttr "L_shoulder_ctrl.s" "L_shoulder_jnt_parentConstraint1.tg[0].ts";
connectAttr "L_shoulder_ctrl.pm" "L_shoulder_jnt_parentConstraint1.tg[0].tpm";
connectAttr "L_shoulder_jnt_parentConstraint1.w0" "L_shoulder_jnt_parentConstraint1.tg[0].tw"
		;
connectAttr "spine2_jnt.ro" "spine2_jnt_orientConstraint1.cro";
connectAttr "spine2_jnt.pim" "spine2_jnt_orientConstraint1.cpim";
connectAttr "spine2_jnt.jo" "spine2_jnt_orientConstraint1.cjo";
connectAttr "spine2_jnt.is" "spine2_jnt_orientConstraint1.is";
connectAttr "spine2_ctrl.r" "spine2_jnt_orientConstraint1.tg[0].tr";
connectAttr "spine2_ctrl.ro" "spine2_jnt_orientConstraint1.tg[0].tro";
connectAttr "spine2_ctrl.pm" "spine2_jnt_orientConstraint1.tg[0].tpm";
connectAttr "spine2_jnt_orientConstraint1.w0" "spine2_jnt_orientConstraint1.tg[0].tw"
		;
connectAttr "spine1_jnt.ro" "spine1_jnt_orientConstraint1.cro";
connectAttr "spine1_jnt.pim" "spine1_jnt_orientConstraint1.cpim";
connectAttr "spine1_jnt.jo" "spine1_jnt_orientConstraint1.cjo";
connectAttr "spine1_jnt.is" "spine1_jnt_orientConstraint1.is";
connectAttr "spine1_ctrl.r" "spine1_jnt_orientConstraint1.tg[0].tr";
connectAttr "spine1_ctrl.ro" "spine1_jnt_orientConstraint1.tg[0].tro";
connectAttr "spine1_ctrl.pm" "spine1_jnt_orientConstraint1.tg[0].tpm";
connectAttr "spine1_jnt_orientConstraint1.w0" "spine1_jnt_orientConstraint1.tg[0].tw"
		;
connectAttr "root_jnt.s" "L_hip_jnt.is";
connectAttr "L_hip_jnt.s" "L_knee_jnt.is";
connectAttr "L_knee_jnt.s" "L_ankle_jnt.is";
connectAttr "L_ankle_jnt.tx" "effector1.tx";
connectAttr "L_ankle_jnt.ty" "effector1.ty";
connectAttr "L_ankle_jnt.tz" "effector1.tz";
connectAttr "L_ankle_jnt.opm" "effector1.opm";
connectAttr "root_jnt.ro" "root_jnt_parentConstraint1.cro";
connectAttr "root_jnt.pim" "root_jnt_parentConstraint1.cpim";
connectAttr "root_jnt.rp" "root_jnt_parentConstraint1.crp";
connectAttr "root_jnt.rpt" "root_jnt_parentConstraint1.crt";
connectAttr "root_jnt.jo" "root_jnt_parentConstraint1.cjo";
connectAttr "cog_ctrl.t" "root_jnt_parentConstraint1.tg[0].tt";
connectAttr "cog_ctrl.rp" "root_jnt_parentConstraint1.tg[0].trp";
connectAttr "cog_ctrl.rpt" "root_jnt_parentConstraint1.tg[0].trt";
connectAttr "cog_ctrl.r" "root_jnt_parentConstraint1.tg[0].tr";
connectAttr "cog_ctrl.ro" "root_jnt_parentConstraint1.tg[0].tro";
connectAttr "cog_ctrl.s" "root_jnt_parentConstraint1.tg[0].ts";
connectAttr "cog_ctrl.pm" "root_jnt_parentConstraint1.tg[0].tpm";
connectAttr "root_jnt_parentConstraint1.w0" "root_jnt_parentConstraint1.tg[0].tw"
		;
connectAttr "cog_ctrl_translateY.o" "cog_ctrl.ty";
connectAttr "L_foot_ctrl_grp_parentConstraint1.ctx" "L_foot_ctrl_grp.tx";
connectAttr "L_foot_ctrl_grp_parentConstraint1.cty" "L_foot_ctrl_grp.ty";
connectAttr "L_foot_ctrl_grp_parentConstraint1.ctz" "L_foot_ctrl_grp.tz";
connectAttr "L_foot_ctrl_grp_parentConstraint1.crx" "L_foot_ctrl_grp.rx";
connectAttr "L_foot_ctrl_grp_parentConstraint1.cry" "L_foot_ctrl_grp.ry";
connectAttr "L_foot_ctrl_grp_parentConstraint1.crz" "L_foot_ctrl_grp.rz";
connectAttr "L_hip_jnt.msg" "L_leg_ikh.hsj";
connectAttr "effector1.hp" "L_leg_ikh.hee";
connectAttr "ikRPsolver.msg" "L_leg_ikh.hsv";
connectAttr "L_leg_ikh_poleVectorConstraint1.ctx" "L_leg_ikh.pvx";
connectAttr "L_leg_ikh_poleVectorConstraint1.cty" "L_leg_ikh.pvy";
connectAttr "L_leg_ikh_poleVectorConstraint1.ctz" "L_leg_ikh.pvz";
connectAttr "unitConversion1.o" "L_leg_ikh.twi";
connectAttr "L_leg_ikh.pim" "L_leg_ikh_poleVectorConstraint1.cpim";
connectAttr "L_hip_jnt.pm" "L_leg_ikh_poleVectorConstraint1.ps";
connectAttr "L_hip_jnt.t" "L_leg_ikh_poleVectorConstraint1.crp";
connectAttr "L_knee_pole_ctrl.t" "L_leg_ikh_poleVectorConstraint1.tg[0].tt";
connectAttr "L_knee_pole_ctrl.rp" "L_leg_ikh_poleVectorConstraint1.tg[0].trp";
connectAttr "L_knee_pole_ctrl.rpt" "L_leg_ikh_poleVectorConstraint1.tg[0].trt";
connectAttr "L_knee_pole_ctrl.pm" "L_leg_ikh_poleVectorConstraint1.tg[0].tpm";
connectAttr "L_leg_ikh_poleVectorConstraint1.w0" "L_leg_ikh_poleVectorConstraint1.tg[0].tw"
		;
connectAttr "L_foot_ctrl_grp.ro" "L_foot_ctrl_grp_parentConstraint1.cro";
connectAttr "L_foot_ctrl_grp.pim" "L_foot_ctrl_grp_parentConstraint1.cpim";
connectAttr "L_foot_ctrl_grp.rp" "L_foot_ctrl_grp_parentConstraint1.crp";
connectAttr "L_foot_ctrl_grp.rpt" "L_foot_ctrl_grp_parentConstraint1.crt";
connectAttr "main_ctrl.t" "L_foot_ctrl_grp_parentConstraint1.tg[0].tt";
connectAttr "main_ctrl.rp" "L_foot_ctrl_grp_parentConstraint1.tg[0].trp";
connectAttr "main_ctrl.rpt" "L_foot_ctrl_grp_parentConstraint1.tg[0].trt";
connectAttr "main_ctrl.r" "L_foot_ctrl_grp_parentConstraint1.tg[0].tr";
connectAttr "main_ctrl.ro" "L_foot_ctrl_grp_parentConstraint1.tg[0].tro";
connectAttr "main_ctrl.s" "L_foot_ctrl_grp_parentConstraint1.tg[0].ts";
connectAttr "main_ctrl.pm" "L_foot_ctrl_grp_parentConstraint1.tg[0].tpm";
connectAttr "L_foot_ctrl_grp_parentConstraint1.w0" "L_foot_ctrl_grp_parentConstraint1.tg[0].tw"
		;
connectAttr "cog_ctrl.t" "L_foot_ctrl_grp_parentConstraint1.tg[1].tt";
connectAttr "cog_ctrl.rp" "L_foot_ctrl_grp_parentConstraint1.tg[1].trp";
connectAttr "cog_ctrl.rpt" "L_foot_ctrl_grp_parentConstraint1.tg[1].trt";
connectAttr "cog_ctrl.r" "L_foot_ctrl_grp_parentConstraint1.tg[1].tr";
connectAttr "cog_ctrl.ro" "L_foot_ctrl_grp_parentConstraint1.tg[1].tro";
connectAttr "cog_ctrl.s" "L_foot_ctrl_grp_parentConstraint1.tg[1].ts";
connectAttr "cog_ctrl.pm" "L_foot_ctrl_grp_parentConstraint1.tg[1].tpm";
connectAttr "L_foot_ctrl_grp_parentConstraint1.w1" "L_foot_ctrl_grp_parentConstraint1.tg[1].tw"
		;
connectAttr "foot_space_rev.ox" "L_foot_ctrl_grp_parentConstraint1.w0";
connectAttr "L_foot_ctrl.space" "L_foot_ctrl_grp_parentConstraint1.w1";
connectAttr "skinCluster1.og[0]" "body_geoShape.i";
connectAttr "polyCylinder1.out" "body_geoShapeOrig.i";
connectAttr "skinCluster2.og[0]" "leg_geoShape.i";
connectAttr "polyCylinder2.out" "leg_geoShapeOrig.i";
connectAttr "skinCluster3.og[0]" "arm_geoShape.i";
connectAttr "polyCylinder3.out" "arm_geoShapeOrig.i";
relationship "link" ":lightLinker1" ":initialShadingGroup.message" ":defaultLightSet.message";
relationship "link" ":lightLinker1" ":initialParticleSE.message" ":defaultLightSet.message";
relationship "shadowLink" ":lightLinker1" ":initialShadingGroup.message" ":defaultLightSet.message";
relationship "shadowLink" ":lightLinker1" ":initialParticleSE.message" ":defaultLightSet.message";
connectAttr "layerManager.dli[0]" "defaultLayer.id";
connectAttr "renderLayerManager.rlmi[0]" "defaultRenderLayer.rlid";
connectAttr "L_foot_ctrl.space" "foot_space_rev.ix";
connectAttr "L_foot_ctrl.kneeTwist" "knee_twist_md.i1x";
connectAttr "knee_twist_md.ox" "unitConversion1.i";
connectAttr "head_ctrl.squash" "neck_jnt_scaleY.i";
connectAttr "body_geoShapeOrig.w" "skinCluster1.ip[0].ig";
connectAttr "body_geoShapeOrig.o" "skinCluster1.orggeom[0]";
connectAttr "bindPose1.msg" "skinCluster1.bp";
connectAttr "root_jnt.wm" "skinCluster1.ma[0]";
connectAttr "spine1_jnt.wm" "skinCluster1.ma[1]";
connectAttr "spine2_jnt.wm" "skinCluster1.ma[2]";
connectAttr "neck_jnt.wm" "skinCluster1.ma[3]";
connectAttr "root_jnt.liw" "skinCluster1.lw[0]";
connectAttr "spine1_jnt.liw" "skinCluster1.lw[1]";
connectAttr "spine2_jnt.liw" "skinCluster1.lw[2]";
connectAttr "neck_jnt.liw" "skinCluster1.lw[3]";
connectAttr "root_jnt.obcc" "skinCluster1.ifcl[0]";
connectAttr "spine1_jnt.obcc" "skinCluster1.ifcl[1]";
connectAttr "spine2_jnt.obcc" "skinCluster1.ifcl[2]";
connectAttr "neck_jnt.obcc" "skinCluster1.ifcl[3]";
connectAttr "hero_rig.msg" "bindPose1.m[0]";
connectAttr "skeleton.msg" "bindPose1.m[1]";
connectAttr "root_jnt.msg" "bindPose1.m[2]";
connectAttr "spine1_jnt.msg" "bindPose1.m[3]";
connectAttr "spine2_jnt.msg" "bindPose1.m[4]";
connectAttr "neck_jnt.msg" "bindPose1.m[5]";
connectAttr "bindPose1.w" "bindPose1.p[0]";
connectAttr "bindPose1.m[0]" "bindPose1.p[1]";
connectAttr "bindPose1.m[1]" "bindPose1.p[2]";
connectAttr "bindPose1.m[2]" "bindPose1.p[3]";
connectAttr "bindPose1.m[3]" "bindPose1.p[4]";
connectAttr "bindPose1.m[4]" "bindPose1.p[5]";
connectAttr "root_jnt.bps" "bindPose1.wm[2]";
connectAttr "spine1_jnt.bps" "bindPose1.wm[3]";
connectAttr "spine2_jnt.bps" "bindPose1.wm[4]";
connectAttr "neck_jnt.bps" "bindPose1.wm[5]";
connectAttr "leg_geoShapeOrig.w" "skinCluster2.ip[0].ig";
connectAttr "leg_geoShapeOrig.o" "skinCluster2.orggeom[0]";
connectAttr "bindPose2.msg" "skinCluster2.bp";
connectAttr "L_hip_jnt.wm" "skinCluster2.ma[0]";
connectAttr "L_knee_jnt.wm" "skinCluster2.ma[1]";
connectAttr "L_ankle_jnt.wm" "skinCluster2.ma[2]";
connectAttr "L_hip_jnt.liw" "skinCluster2.lw[0]";
connectAttr "L_knee_jnt.liw" "skinCluster2.lw[1]";
connectAttr "L_ankle_jnt.liw" "skinCluster2.lw[2]";
connectAttr "L_hip_jnt.obcc" "skinCluster2.ifcl[0]";
connectAttr "L_knee_jnt.obcc" "skinCluster2.ifcl[1]";
connectAttr "L_ankle_jnt.obcc" "skinCluster2.ifcl[2]";
connectAttr "hero_rig.msg" "bindPose2.m[0]";
connectAttr "skeleton.msg" "bindPose2.m[1]";
connectAttr "root_jnt.msg" "bindPose2.m[2]";
connectAttr "L_hip_jnt.msg" "bindPose2.m[3]";
connectAttr "L_knee_jnt.msg" "bindPose2.m[4]";
connectAttr "L_ankle_jnt.msg" "bindPose2.m[5]";
connectAttr "bindPose2.w" "bindPose2.p[0]";
connectAttr "bindPose2.m[0]" "bindPose2.p[1]";
connectAttr "bindPose2.m[1]" "bindPose2.p[2]";
connectAttr "bindPose2.m[2]" "bindPose2.p[3]";
connectAttr "bindPose2.m[3]" "bindPose2.p[4]";
connectAttr "bindPose2.m[4]" "bindPose2.p[5]";
connectAttr "arm_geoShapeOrig.w" "skinCluster3.ip[0].ig";
connectAttr "arm_geoShapeOrig.o" "skinCluster3.orggeom[0]";
connectAttr "bindPose3.msg" "skinCluster3.bp";
connectAttr "L_shoulder_jnt.wm" "skinCluster3.ma[0]";
connectAttr "L_elbow_jnt.wm" "skinCluster3.ma[1]";
connectAttr "L_wrist_jnt.wm" "skinCluster3.ma[2]";
connectAttr "L_shoulder_jnt.liw" "skinCluster3.lw[0]";
connectAttr "L_elbow_jnt.liw" "skinCluster3.lw[1]";
connectAttr "L_wrist_jnt.liw" "skinCluster3.lw[2]";
connectAttr "L_shoulder_jnt.obcc" "skinCluster3.ifcl[0]";
connectAttr "L_elbow_jnt.obcc" "skinCluster3.ifcl[1]";
connectAttr "L_wrist_jnt.obcc" "skinCluster3.ifcl[2]";
connectAttr "hero_rig.msg" "bindPose3.m[0]";
connectAttr "skeleton.msg" "bindPose3.m[1]";
connectAttr "root_jnt.msg" "bindPose3.m[2]";
connectAttr "spine1_jnt.msg" "bindPose3.m[3]";
connectAttr "spine2_jnt.msg" "bindPose3.m[4]";
connectAttr "L_shoulder_jnt.msg" "bindPose3.m[5]";
connectAttr "L_elbow_jnt.msg" "bindPose3.m[6]";
connectAttr "L_wrist_jnt.msg" "bindPose3.m[7]";
connectAttr "bindPose3.w" "bindPose3.p[0]";
connectAttr "bindPose3.m[0]" "bindPose3.p[1]";
connectAttr "bindPose3.m[1]" "bindPose3.p[2]";
connectAttr "bindPose3.m[2]" "bindPose3.p[3]";
connectAttr "bindPose3.m[3]" "bindPose3.p[4]";
connectAttr "bindPose3.m[4]" "bindPose3.p[5]";
connectAttr "bindPose3.m[5]" "bindPose3.p[6]";
connectAttr "bindPose3.m[6]" "bindPose3.p[7]";
connectAttr "defaultRenderLayer.msg" ":defaultRenderingList1.r" -na;
connectAttr "body_geoShape.iog" ":initialShadingGroup.dsm" -na;
connectAttr "leg_geoShape.iog" ":initialShadingGroup.dsm" -na;
connectAttr "arm_geoShape.iog" ":initialShadingGroup.dsm" -na;
connectAttr "ikRPsolver.msg" ":ikSystem.sol" -na;
// End of hero_test.ma

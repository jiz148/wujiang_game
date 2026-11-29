"""R274 hidden partial kit: only confirmed Origin and common skills."""

from wujiang.tactical.heroes.evil_god_hupa_r274 import HupaOriginSkill, HupaRingSkill, HupaTurnSacrifice
from wujiang.tactical.heroes.hupa_completion import HupaAttackRecovery, HupaCellMovement, HupaGiantBurst, HupaGiantEvil, HupaSatanCannon, HupaSatanSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r274",
        skill_fragments={
            "原力（随时魔力点-1发动；对方一次技能发动无效）": HupaOriginSkill,
            "胡帕的圆环（2轮一次；使用时不会解除隐身；可以对场上任何单位使用；可以对隐身单位使用；对击中单位发动以下破魔效果；向此单位指定的方向尽量瞬移5格)": HupaRingSkill,
            "撒旦（一回合一次；仅可在回合开始时使用；此单位攻守数值对调）": HupaSatanSkill,
            "巨神的邪力【1（使用后隐身2轮并且在2轮内速+1；在解除隐身后给予周围敌方单位半破魔伤害，伤害为任意一个周围敌方单位的攻击力）": HupaGiantEvil,
            "撒旦加农炮（一回合一次；对2*5普攻使用时的格子总共连接的格数，例如使用时是两格相连就普攻2次）": HupaSatanCannon,
        },
        traits={
            "此单位在每回合开始时可以破坏周围5*5的一个己方单位来将魔力点+1，魔+1，不可以在一场战斗中用此效果破坏同名的单位": HupaTurnSacrifice,
            "以单位为对象时攻击回魔*单位数量，回血1/4*单位数量": HupaAttackRecovery,
            "此单位每一格可以分开并且单独计算移动次数": HupaCellMovement,
        },
        extra_trait_factories=(HupaGiantBurst,),
    ))

using System; using System.Runtime.CompilerServices;
public class N { public int f; public N next; public int[] a; public virtual int V(){return f;} public int M(){return f;} public struct S{public int x,y;} public S s; public long[] big = null; }
public interface I { int G(); }
public static class T {
  static N n; static int[] arr; static string str; static I itf; static Action act; static object obj; static int zero; static int min=int.MinValue, mone=-1; static long lz; static N[] ns; static byte[,] md;
  [MethodImpl(MethodImplOptions.NoInlining)] static void R(string w, Action x){ string r="nothing thrown"; try { x(); } catch(Exception e){ r=e.GetType().Name; } Console.WriteLine("  "+w+": "+r); }
  static void Take(ref int q){ q++; }
  public static int Main(){
    R("field read",()=>{int v=n.f; zero+=v*0;}); R("field write",()=>{n.f=1;}); R("virtual call",()=>{n.V();}); R("method call",()=>{n.M();});
    R("array item",()=>{arr[3]=1;}); R("array length",()=>{zero+=arr.Length*0;}); R("array foreach",()=>{foreach(var q in ns) n=q;}); R("2D array",()=>{md[1,1]=2;}); R("string length",()=>{zero+=str.Length*0;}); R("string char",()=>{zero+=str[2]*0;});
    R("interface call",()=>{itf.G();}); R("delegate call",()=>{act();}); R("struct in object",()=>{zero+=n.s.y*0;}); R("ref to field",()=>{Take(ref n.f);}); R("ToString",()=>{obj.ToString();}); R("GetType",()=>{obj.GetType();}); R("unbox",()=>{zero+=(int)obj;}); R("lock",()=>{lock(obj){}}); R("throw null",()=>{Exception e=null; throw e;});
    R("divide by zero",()=>{zero=5/zero;}); R("remainder by zero",()=>{zero=5%zero;}); R("long divide by zero",()=>{lz=5L/lz;}); R("min / -1",()=>{zero=(min/mone)*0;});
    return 0; } }
